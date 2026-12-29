from __future__ import annotations

from html import escape
import re
import unicodedata
from typing import Any

_PUNCTUATION = re.compile(r"^[\s\.,!?;:'\"，。！？；：、…—\-]+$")
_ASR_TEXT_PREFIX = re.compile(r"^\s*(?:language\s+[^\s<]+)?<asr_text>\s*")


def _cjk(character: str) -> bool:
    code = ord(character)
    return (
        0x3400 <= code <= 0x9FFF
        or 0x3040 <= code <= 0x30FF
        or 0xAC00 <= code <= 0xD7AF
    )


def _join_text(left: str, right: str) -> str:
    """按前端一致规则拼接；中日韩文字之间不加空格。"""
    if not left:
        return right
    if not right:
        return left
    if left.endswith("\n") or right.startswith("\n"):
        return left + right
    if left[-1].isspace() or right[0].isspace():
        return left + right
    left_joins = _cjk(left[-1]) or unicodedata.category(left[-1]).startswith("P")
    if left_joins and _cjk(right[0]):
        return left + right
    return left + " " + right


def _span(word: str, start: float, end: float) -> dict[str, Any]:
    return {"word": word, "start": round(max(0.0, start), 3), "end": round(max(start, end), 3)}


def words_from_tokens(tokens: list[str], timestamps: list[float], duration: float) -> list[dict[str, Any]]:
    """Convert sherpa token starts into OpenAI-style word spans."""
    if not tokens or len(tokens) != len(timestamps):
        return []
    starts = [float(value) for value in timestamps]
    end_of = lambda index: starts[index + 1] if index + 1 < len(starts) else duration
    words: list[dict[str, Any]] = []

    if any("@@" in token for token in tokens):
        current = ""
        current_start = 0.0
        for index, raw in enumerate(tokens):
            token = raw.strip()
            if not token:
                continue
            if not current:
                current_start = starts[index]
            current += token.removesuffix("@@")
            if not token.endswith("@@"):
                words.append(_span(current, current_start, end_of(index)))
                current = ""
        if current:
            words.append(_span(current, current_start, duration))
        return words

    has_boundaries = any(token.startswith((" ", "▁")) for token in tokens)
    if has_boundaries:
        current = ""
        current_start = 0.0
        current_last = 0
        for index, raw in enumerate(tokens):
            boundary = raw.startswith((" ", "▁"))
            token = raw.lstrip().lstrip("▁")
            if not token:
                continue
            if boundary and current:
                words.append(_span(current, current_start, starts[index]))
                current = ""
            if not current:
                current_start = starts[index]
            current += token
            current_last = index
        if current:
            words.append(_span(current, current_start, end_of(current_last)))
        return words

    for index, raw in enumerate(tokens):
        token = raw.strip().lstrip("▁")
        if not token:
            continue
        if words and _PUNCTUATION.fullmatch(token):
            words[-1]["word"] += token
            words[-1]["end"] = round(max(words[-1]["start"], end_of(index)), 3)
        else:
            words.append(_span(token, starts[index], end_of(index)))
    return words


def merge_segment_transcripts(parts: list[dict[str, Any]], offsets: list[float], duration: float) -> dict[str, Any]:
    """Merge per-segment transcripts (decoded separately) into one result.

    Word/segment/token timestamps shift by each part's audio offset; text joins
    without separators between CJK characters and with spaces between
    word-forming scripts. Paralinguistic labels keep the first non-empty value.
    """
    if len(parts) == 1:
        merged = dict(parts[0])
        for field in ("words", "segments"):
            merged[field] = [dict(row) for row in merged.get(field) or []]
        offset = offsets[0] if offsets else 0.0
        if offset:
            for word in merged.get("words") or []:
                word["start"] = round(word["start"] + offset, 3)
                word["end"] = round(word["end"] + offset, 3)
            for segment in merged.get("segments") or []:
                segment["start"] = round(segment["start"] + offset, 3)
                segment["end"] = round(segment["end"] + offset, 3)
            merged["timestamps"] = [
                float(value) + offset for value in merged.get("timestamps") or []
            ]
        merged["duration"] = round(max(0.0, duration), 3)
        return normalize_transcript(merged, duration) if not merged.get("words") and not merged.get("segments") else merged

    text = ""
    words: list[dict[str, Any]] = []
    segments: list[dict[str, Any]] = []
    tokens: list[str] = []
    timestamps: list[float] = []
    carried: dict[str, Any] = {}
    next_speaker = 1
    for part, offset in zip(parts, offsets):
        labels: dict[str, str] = {}
        part_segments = list(part.get("segments") or [])
        part_text = str(part.get("text") or "").strip()
        has_speaker = any(segment.get("speaker") for segment in part_segments if isinstance(segment, dict))
        if has_speaker:
            # 分人结果每句一行，段间同样换行，避免两段的句子粘成一行。
            piece = "\n".join(str(s.get("text") or "").strip() for s in part_segments if str(s.get("text") or "").strip()) or part_text
            text = f"{text}\n{piece}" if text and piece else text + piece
        else:
            text = _join_text(text, part_text)
        for word in part.get("words") or []:
            shifted = dict(word)
            shifted["start"] = round(float(word.get("start", 0.0)) + offset, 3)
            shifted["end"] = round(max(shifted["start"], float(word.get("end", 0.0)) + offset), 3)
            words.append(shifted)
        for segment in part_segments:
            shifted = dict(segment)
            if label := segment.get("speaker"):
                if label not in labels:
                    labels[label] = f"S{next_speaker:02d}"
                    next_speaker += 1
                shifted["speaker"] = labels[label]
            shifted["id"] = len(segments)
            shifted["start"] = round(float(segment.get("start", 0.0)) + offset, 3)
            shifted["end"] = round(max(shifted["start"], float(segment.get("end", 0.0)) + offset), 3)
            segments.append(shifted)
        tokens.extend(part.get("tokens") or [])
        timestamps.extend(float(value) + offset for value in part.get("timestamps") or [])
        for key in ("lang", "emotion", "event", "language"):
            if key not in carried and part.get(key):
                carried[key] = part[key]

    merged: dict[str, Any] = {
        "text": text,
        "tokens": tokens,
        "timestamps": timestamps,
        "words": words,
        "segments": segments,
        "duration": round(max(0.0, duration), 3),
    }
    merged.update(carried)
    return merged


def normalize_transcript(parsed: dict[str, Any], duration: float) -> dict[str, Any]:
    text = _ASR_TEXT_PREFIX.sub("", str(parsed.get("text") or "")).strip()
    tokens = [str(value) for value in (parsed.get("tokens") or [])]
    timestamps = list(parsed.get("timestamps") or [])
    if parsed.get("segments") and any(segment.get("speaker") for segment in parsed["segments"]):
        # 保留分人模型给出的原始分句（模型文本来自标签拼接时以分句为准）和单独对齐的词时间。
        parsed.update(
            text="\n".join(str(s.get("text") or "").strip() for s in parsed["segments"] if str(s.get("text") or "").strip()) or text,
            duration=round(max(0.0, duration), 3),
            tokens=tokens,
            timestamps=[float(value) for value in timestamps],
        )
        return parsed
    words = words_from_tokens(tokens, timestamps, duration)
    parsed["text"] = text
    parsed["tokens"] = tokens
    parsed["timestamps"] = [float(value) for value in timestamps]
    parsed["duration"] = round(max(0.0, duration), 3)
    parsed["words"] = words
    parsed["segments"] = (
        [{"id": 0, "start": words[0]["start"], "end": words[-1]["end"], "text": text}]
        if words and text
        else []
    )
    return parsed


def subtitle(result: dict[str, Any], format: str) -> str:
    if format not in {"srt", "vtt"}:
        raise ValueError(f"unsupported subtitle format: {format}")
    segments = [s for s in (result.get("segments") or []) if isinstance(s, dict) and str(s.get("text") or "").strip()]
    if not segments and result.get("text"):
        segments = [{"start": 0.0, "end": result.get("duration", 0.0), "text": result["text"]}]

    def clock(value: float, separator: str) -> str:
        try:
            seconds_value = float(value)
        except (TypeError, ValueError):
            seconds_value = 0.0
        milliseconds = max(0, round(seconds_value * 1000))
        hours, milliseconds = divmod(milliseconds, 3_600_000)
        minutes, milliseconds = divmod(milliseconds, 60_000)
        seconds, milliseconds = divmod(milliseconds, 1000)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{milliseconds:03d}"

    separator = "." if format == "vtt" else ","
    blocks = []
    for index, segment in enumerate(segments, 1):
        name = " ".join(str(segment.get("speaker") or "").split())
        # 清除控制字符，避免 NUL/换页等破坏字幕块解析；CRLF/CR 统一为 LF，空行压缩为单换行避免拆散字幕块。
        raw_text = "".join(ch if ch in "\r\n\t" or ord(ch) >= 32 else " " for ch in str(segment["text"]))
        body = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        body = re.sub(r"\n\s*\n+", "\n", body.strip())
        if format == "vtt":
            body = escape(body, quote=False)
            if name:
                body = f"<v {escape(name, quote=False)}>{body}"
        else:
            if name:
                body = f"{name}: {body}"
        blocks.append(
            f"{index}\n{clock(segment['start'], separator)} --> {clock(segment['end'], separator)}\n"
            f"{body}\n"
        )
    return ("WEBVTT\n\n" if format == "vtt" else "") + "\n".join(blocks)
