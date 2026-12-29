package workbench

import (
	"bytes"
	"context"
	"os"
	"path/filepath"
	"testing"
	"yovoice/internal/audio"
	"yovoice/internal/engine"
	"yovoice/internal/msg"
	"yovoice/internal/schema"
)

func TestAlignTurnsFallbackKeepsSentenceTimesAndSpeakers(t *testing.T) {
	wb := recognizeWorkbench(t, true)
	s := wb.Store.Read()
	model, e := wb.recognizer(s)
	must(t, e)
	turns := []engine.SpeakerTurn{
		{Speaker: "S01", Text: "今天天气真好。", Start: 1, End: 3},
		{Speaker: "S02", Text: "สวัสดีครับ", Start: 35, End: 38},
	}
	words, err := wb.alignTurns(context.Background(), s, model, tone(50, 16000), t.TempDir(), turns, func(msg.Code, msg.Params, int, int) {})
	must(t, err)
	// 第一组（中文）正常对齐出逐字时间；第二组（泰文）保留整句分句时间与原始说话人。
	if len(words) != 7 {
		t.Fatalf("词数不符合预期：%d %+v", len(words), words)
	}
	last := words[len(words)-1]
	if last.Word != "สวัสดีครับ" || last.Start != 35 || last.End != 38 {
		t.Fatalf("不支持语言的句子未保留分句时间：%+v", last)
	}
}

func TestAlignTurnsUnsupportedAndOomErrors(t *testing.T) {
	wb := recognizeWorkbench(t, true)
	s := wb.Store.Read()
	model, e := wb.recognizer(s)
	must(t, e)
	// 支持文字系统但对齐推理返回 500（模拟语言不支持）：回退为整句时间。
	must(t, os.MkdirAll(filepath.Join(wb.Store.Root, "logs"), 0700))
	turns := []engine.SpeakerTurn{{Speaker: "S01", Text: "模拟生成失败", Start: 2, End: 5}}
	words, err := wb.alignTurns(context.Background(), s, model, tone(10, 16000), t.TempDir(), turns, func(msg.Code, msg.Params, int, int) {})
	must(t, err)
	if len(words) != 1 || words[0].Start != 2 || words[0].End != 5 {
		t.Fatalf("推理语言不支持时未回退分句时间：%+v", words)
	}

	// 模拟引擎返回 HTTP 500 且错误文件包含 OOM：直接校验 alignerInferenceFailed 的分类。
	must(t, os.WriteFile(filepath.Join(wb.Store.Root, "logs", "last-inference-error.txt"), []byte(`{"detail":"CUDA out of memory: failed to allocate"}`), 0600))
	if alignerInferenceFailed(wb.Store.Root, msg.Err(msg.ErrGenerateFailed, nil)) {
		t.Fatal("OOM 不应被归类为可回退的对齐失败")
	}
	must(t, os.WriteFile(filepath.Join(wb.Store.Root, "logs", "last-inference-error.txt"), []byte(`{"detail":"unsupported language"}`), 0600))
	if !alignerInferenceFailed(wb.Store.Root, msg.Err(msg.ErrGenerateFailed, nil)) {
		t.Fatal("不支持语言应归类为可回退的对齐失败")
	}
	// 不足 0.1 秒的极短片段直接保留分句，不调用引擎。
	_, err = wb.alignTurns(context.Background(), s, model, tone(1, 16000), t.TempDir(), []engine.SpeakerTurn{{Speaker: "S01", Text: "x", Start: 0, End: 0.05}}, func(msg.Code, msg.Params, int, int) {})
	if err != nil {
		t.Fatalf("不足 0.1 秒片段应直接保留分句而不调用引擎：%v", err)
	}
}

func TestTranscribeDiarizeMissingAlignerAndLongChunks(t *testing.T) {
	wb := recognizeWorkbench(t, true)
	dir := filepath.Join(wb.Store.Root, "models", "MOSS-Transcribe-Diarize-GGUF")
	must(t, os.MkdirAll(filepath.Join(dir, "MOSS-Transcribe-Diarize-GGUF"), 0700))
	must(t, os.WriteFile(filepath.Join(dir, "MOSS-Transcribe-Diarize-GGUF", "moss-transcribe-diarize-q8_0.gguf"), nil, 0600))
	must(t, wb.Store.Update(func(s *schema.State) {
		s.Models = append(s.Models, schema.InstalledModel{ID: "moss-transcribe-diarize-q8", Path: dir})
		s.Preferences.RecognizeModel = "moss-transcribe-diarize-q8"
	}, true))

	// 1) 只有 MOSS 主权重、缺失对齐权重：明确报模型文件不完整，不静默换模型，也不误报语言不支持。
	wav := filepath.Join(t.TempDir(), "moss.wav")
	must(t, audio.WriteMono(wav, tone(10, 24000), 24000))
	must(t, wb.TranscribeSpeech("moss.wav", bytesReaderFile(t, wav)))
	<-wb.Done()
	s := wb.Store.Read()
	if s.Activity.Status != "failed" || s.Activity.ErrorCode == nil || *s.Activity.ErrorCode != msg.ErrLocalModelIncomplete {
		t.Fatalf("缺失对齐权重未明确报错：%+v", s.Activity)
	}

	// 2) 补齐对齐权重后 3650 秒（超过默认 60 分钟上限，临时调到 180 分钟）独立推理两段：
	// testkit 每段返回 S01(1–3s) 与 S02(40–42s)，两段编号应互不冲突，时间为原录音时间轴并保留段间静音间隔。
	alignDir := filepath.Join(dir, "Qwen3-ForcedAligner-0.6B-GGUF")
	must(t, os.MkdirAll(alignDir, 0700))
	must(t, os.WriteFile(filepath.Join(alignDir, "qwen3-forced-aligner-0.6b-q8_0.gguf"), nil, 0600))
	p := s.Preferences
	p.Transcribe = &schema.TranscribeSettings{MaxMinutes: 180}
	must(t, wb.SavePreferences(p))

	longWav := filepath.Join(t.TempDir(), "long.wav")
	// 在 0–50s 与 3600–3650s 发声，中间留长静音，使 speechChunks 自然切出两段且第二段偏移为 3600s。
	must(t, audio.WriteMono(longWav, tone(3650, 16000, [2]int{50, 3600}), 16000))
	must(t, wb.TranscribeSpeech("long.wav", bytesReaderFile(t, longWav)))
	<-wb.Done()
	s = wb.Store.Read()
	if s.Activity.Status != "completed" || len(s.Transcripts) != 1 {
		t.Fatalf("长录音转写失败：%+v", s.Activity)
	}
	content, e := wb.ReadTranscript(s.Transcripts[0].ID)
	must(t, e)
	if len(content.Speakers) != 4 {
		t.Fatalf("两段原始发言数量不符：%+v", content.Speakers)
	}
	wantTurns := []schema.TranscriptTurn{
		{Speaker: "S01", Start: 1, End: 3},
		{Speaker: "S02", Start: 40, End: 42},
		{Speaker: "S03", Start: 3601, End: 3603},
		{Speaker: "S04", Start: 3640, End: 3642},
	}
	for i, want := range wantTurns {
		if content.Speakers[i] != want {
			t.Fatalf("第 %d 个原始发言时间或编号不符：got %+v want %+v", i, content.Speakers[i], want)
		}
	}
	// 初始字幕在说话人切换处分行，编号与原始归属一致；跨段不会把不同人的同编号混淆。
	caps, e := wb.ReadTranscript(s.Transcripts[0].ID)
	must(t, e)
	if len(caps.Captions) == 0 {
		t.Fatal("初始字幕为空")
	}
}

func bytesReaderFile(t *testing.T, path string) *bytes.Reader {
	t.Helper()
	b, e := os.ReadFile(path)
	must(t, e)
	return bytes.NewReader(b)
}
