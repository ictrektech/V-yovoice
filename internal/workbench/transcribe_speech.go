package workbench

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"
	"unicode"
	"yovoice/internal/audio"
	"yovoice/internal/catalog"
	"yovoice/internal/diag"
	"yovoice/internal/engine"
	"yovoice/internal/msg"
	"yovoice/internal/schema"
)

// 每段最多 30 秒；识别和逐词对齐都按段完成。区分说话人的模型整段识别，说话人编号才能前后一致，
// 超过 60 分钟时才切开（各段的编号各自从头开始）；逐词对齐另按 alignWindow 分组。
const transcribeChunk, diarizeChunk = 30.0, 3600.0

// startTranscribeSpeech 接管上传文件；只有任务成功提交时才把所选音轨移入转写记录。
// video 不为空时（见 transcribeTracks）上传的原视频以该扩展名一并移入 outputs 供预览，失败或取消时照常删除。
func (w *Workbench) startTranscribeSpeech(original, upload, converter string, track int, video string) (err error) {
	defer func() {
		if err != nil {
			_ = os.Remove(upload)
		}
	}()
	w.edit.Lock()
	defer w.edit.Unlock()
	s := w.Store.Read()
	model, err := w.recognizer(s)
	if err != nil {
		return err
	}
	family := modelFamily(model.ID)
	settings := schema.TranscribeSettings{}
	if s.Preferences.Transcribe != nil {
		settings = *s.Preferences.Transcribe
	}
	var splitter schema.InstalledModel
	if settings.IsolateVocals {
		splitter, err = w.toolModel(s, "bs_roformer", "lyric_align")
		if err != nil {
			return toolMissing(err, msg.ErrTranscribeVocalModel)
		}
		if converter == "" {
			converter, err = audio.Converter()
			if err != nil {
				return err
			}
		}
	}
	seconds := settings.Minutes() * 60
	_, err = w.start("generate", msg.ActivityRecognize, nil, &model.ID, func(ctx context.Context) error {
		defer os.Remove(upload)
		dir, err := w.workDir("transcribe-")
		if err != nil {
			return err
		}
		defer os.RemoveAll(dir)
		wav := upload
		if converter != "" {
			wav = filepath.Join(dir, "source.wav")
			channels, rate := 1, 24000
			if settings.IsolateVocals {
				channels, rate = 2, separateRate
			}
			if err := audio.ConvertTrack(ctx, converter, upload, wav, track-1, channels, rate, seconds+1); err != nil {
				return err
			}
		}
		duration, err := audio.Duration(wav)
		if err != nil {
			return err
		}
		if duration > float64(seconds) {
			return msg.Err(msg.ErrTranscribeDuration, msg.Params{"minutes": seconds / 60})
		}
		var speech []float32
		if settings.IsolateVocals {
			speech, err = w.transcribeVocals(ctx, s, splitter, converter, wav, dir, duration)
		} else {
			var samples []float32
			var rate int
			samples, rate, err = audio.ReadMono(wav)
			if err == nil {
				speech = audio.Resample(samples, rate, recognizeRate)
			}
		}
		if err != nil {
			return err
		}
		if settings.NormalizeLoudness {
			if err := audio.NormalizeMono(ctx, speech, recognizeRate, -18, -1); err != nil {
				return err
			}
		}
		limit := transcribeChunk
		if catalog.Diarizes(family) {
			limit = diarizeChunk
		}
		chunks := speechChunks(speech, recognizeRate, int(limit*recognizeRate))
		var text, language string
		var words []schema.LyricWord
		var turns []schema.TranscriptTurn
		// 识别后另行对齐的模型分两遍：先识别全部片段，再换对齐模型逐段对齐，引擎只切换一次模型。
		separate := catalog.AlignsSeparately(family)
		steps := len(chunks)
		if separate {
			steps *= 2
		}
		parts := make([]string, len(chunks))
		heard := make([]engine.Recognition, len(chunks))
		for j, c := range chunks {
			parts[j] = filepath.Join(dir, fmt.Sprintf("part-%d.wav", j))
			if e := audio.WriteMono(parts[j], recognizeInput(family, speech[c[0]:c[1]]), recognizeRate); e != nil {
				return e
			}
			// 引擎就绪后报告的“正在识别”换成带段数的进度；启动引擎等其他消息照常显示。
			progress := func(code msg.Code, params msg.Params) {
				if code == msg.ActivityRecognize {
					code, params = msg.ActivityTranscribeSpeech, msg.Params{"done": j + 1, "total": len(chunks)}
				}
				w.progress(code, params, int64(j), int64(steps))
			}
			result, e := w.engine.Recognize(ctx, *s.RuntimePath, model, s.Preferences.Backend, parts[j], true, progress)
			if e != nil {
				return e
			}
			heard[j] = result
			if catalog.Diarizes(family) && text != "" && result.Text != "" {
				// 各句已按行相连，段与段之间同样换行，字幕不会把两段的句子并成一行。
				text += "\n"
			}
			text = joinSpeech(text, result.Text)
			if language == "" {
				language = result.Language
			}
		}
		nextSpeaker := 1
		for j, c := range chunks {
			result := heard[j]
			offset := float64(c[0]) / recognizeRate
			if catalog.Diarizes(family) {
				// 独立推理段的相同编号可能属于不同的人：按段顺序分配互不冲突的 S01、S02……
				result.Turns = renumberChunkSpeakers(result.Turns, &nextSpeaker)
				for _, t := range result.Turns {
					turns = append(turns, schema.TranscriptTurn{Speaker: t.Speaker, Start: round3(offset + t.Start), End: round3(offset + max(t.Start, t.End))})
				}
				if alignerWeightsMissing(model) {
					return msg.Err(msg.ErrLocalModelIncomplete, nil)
				}
				// 对齐排在全部识别之后，进度条从一半处走到头；对齐模型启动时报告的“正在启动引擎”等消息照常显示。
				progress := func(code msg.Code, params msg.Params, done, total int) {
					w.progress(code, params, int64(len(chunks)*total+j*total+done), int64(len(chunks)*total*2))
				}
				aligned, e := w.alignTurns(ctx, s, model, speech[c[0]:c[1]], dir, result.Turns, progress)
				if e != nil {
					return e
				}
				for _, a := range aligned {
					start := offset + a.Start
					words = append(words, schema.LyricWord{Word: a.Word, Start: round3(start), End: round3(max(start, offset+a.End))})
				}
				continue
			}
			if separate && strings.TrimSpace(result.Text) != "" {
				lang := result.Language
				if lang == "" {
					lang = alignLanguage(result.Text)
				}
				// 对齐模型启动时报告“正在启动引擎”等消息，启动后不再报告，这里先显示对齐进度。
				progress := func(code msg.Code, params msg.Params) { w.progress(code, params, int64(len(chunks)+j), int64(steps)) }
				progress(msg.ActivityAlignText, msg.Params{"done": j + 1, "total": len(chunks)})
				aligned, e := w.engine.AlignWords(ctx, *s.RuntimePath, model, s.Preferences.Backend, parts[j], result.Text, lang, progress)
				if e != nil {
					return e
				}
				// 字幕断句靠词与词之间的标点，对齐结果里和识别模型一样只留词本身。
				result.Words = slices.DeleteFunc(aligned, func(a engine.AlignedWord) bool {
					return strings.TrimFunc(a.Word, func(r rune) bool { return unicode.IsPunct(r) || unicode.IsSpace(r) }) == ""
				})
			}
			for _, a := range result.Words {
				start := offset + a.Start
				words = append(words, schema.LyricWord{Word: a.Word, Start: round3(start), End: round3(max(start, offset+a.End))})
			}
		}
		if strings.TrimSpace(text) == "" {
			return msg.Err(msg.ErrTranscribeEmpty, nil)
		}
		diag.Log(w.Store.Root, "speech.transcribed", "seconds", round3(duration), "chunks", len(chunks), "chars", schema.TextLen(text), "words", len(words), "turns", len(turns), "language", language)
		if words == nil {
			words = []schema.LyricWord{}
		}
		record := schema.Transcript{ID: schema.NewID(), Name: transcriptName(original), Language: language, Duration: round3(duration), CreatedAt: time.Now().UTC()}
		record.AudioFile = record.ID + ".wav"
		source := ""
		// 直接送去识别的 WAV 本身就是上传文件，不会带视频；只有转换过的上传才可能另存原视频。
		if video != "" && wav != upload {
			record.VideoFile, source = record.ID+video, upload
		}
		if settings.IsolateVocals {
			// 双声道原音轨只供分离使用，试听保留未处理的原音轨，但统一转成 24 kHz 单声道。
			playback := filepath.Join(dir, "playback.wav")
			if err := audio.ConvertWithLimit(ctx, converter, wav, playback, seconds); err != nil {
				return err
			}
			wav = playback
		}
		if err := ctx.Err(); err != nil {
			return err
		}
		return w.saveTranscript(record, schema.TranscriptContent{Text: text, Words: words, Speakers: turns}, wav, source)
	})
	if err == nil {
		w.tagActivity("transcribe")
	}
	return err
}

// 每分钟分别分离人声，长录音不会一次性占用分轨模型的内存。
// 各段前后多取两秒供模型处理边界，只保留对应原时间轴的中间部分。
func (w *Workbench) transcribeVocals(ctx context.Context, s schema.State, model schema.InstalledModel, converter, wav, dir string, duration float64) ([]float32, error) {
	const segmentSeconds, contextSeconds = 60, 2
	total := int(duration * recognizeRate)
	speech := make([]float32, total)
	part, vocals := filepath.Join(dir, "vocal-input.wav"), filepath.Join(dir, "vocals.wav")
	segments := (total + segmentSeconds*recognizeRate - 1) / (segmentSeconds * recognizeRate)
	for i := range segments {
		start := i * segmentSeconds
		windowStart := max(0, start-contextSeconds)
		windowLength := start - windowStart + segmentSeconds + contextSeconds
		if err := audio.StereoSegment(ctx, converter, wav, part, separateRate, windowStart, windowLength); err != nil {
			return nil, err
		}
		progress := func(code msg.Code, params msg.Params) { w.progress(code, params, int64(i), int64(segments)) }
		if err := w.engine.SeparateVocals(ctx, *s.RuntimePath, model, s.Preferences.Backend, part, vocals, progress); err != nil {
			return nil, err
		}
		voice, rate, err := audio.ReadMono(vocals)
		if err != nil {
			return nil, err
		}
		samples := audio.Resample(voice, rate, recognizeRate)
		offset := (start - windowStart) * recognizeRate
		// 分离结果较短时，未覆盖的区间保留静音，后续片段的时间不变。
		end := min(total, (start+segmentSeconds)*recognizeRate)
		copy(speech[start*recognizeRate:end], samples[min(len(samples), offset):])
		_ = os.Remove(vocals)
	}
	return speech, nil
}

// alignWindow 是区分说话人的识别结果逐词对齐时每组的最长秒数：相邻几句合成一组对齐，一句本身更长时单独成组。
const alignWindow = 30.0

func speakerLabel(n int) string {
	return fmt.Sprintf("S%02d", n)
}

// renumberChunkSpeakers 为一段独立识别结果的说话人按首次出现顺序分配全局不冲突的编号，
// 返回带新编号的副本；*next 是下一段可用的起始序号。空白编号保持空白。
func renumberChunkSpeakers(turns []engine.SpeakerTurn, next *int) []engine.SpeakerTurn {
	names := make(map[string]string)
	renumbered := slices.Clone(turns)
	for k := range renumbered {
		label := strings.TrimSpace(renumbered[k].Speaker)
		if label == "" {
			renumbered[k].Speaker = ""
			continue
		}
		if names[label] == "" {
			names[label] = speakerLabel(*next)
			*next++
		}
		renumbered[k].Speaker = names[label]
	}
	return renumbered
}

// alignSupportedLanguage 判断文字是否只用 Qwen3 Forced Aligner 支持的文字系统（汉字、假名、谚文、拉丁、西里尔字母）。
// 含泰文、阿拉伯文、天城文等其他文字系统的句子直接沿用分句时间，不调用对齐器。
func alignSupportedLanguage(text string) bool {
	hasLetter := false
	for _, r := range text {
		if unicode.IsLetter(r) {
			hasLetter = true
			if !unicode.In(r, unicode.Han, unicode.Hiragana, unicode.Katakana, unicode.Hangul, unicode.Latin, unicode.Cyrillic) {
				return false
			}
		}
	}
	return hasLetter
}

// alignerWeightsMissing 在对齐前检查包内对齐权重是否就位，缺失时返回明确的模型不完整错误，
// 而不是等引擎启动失败或误判成“语言不支持”。
func alignerWeightsMissing(model schema.InstalledModel) bool {
	definition, err := catalog.Lookup(model.ID)
	if err != nil {
		return false
	}
	definition = definition.InstalledVersion(model.SHA256)
	for _, file := range definition.PackageFiles() {
		if !strings.HasPrefix(file.Path, "Qwen3-ForcedAligner") {
			continue
		}
		local := filepath.Join(model.Path, filepath.FromSlash(definition.LocalPath(file.Path)))
		info, err := os.Stat(local)
		if err != nil || !info.Mode().IsRegular() {
			return true
		}
	}
	return false
}

// alignerInferenceFailed 判断对齐请求失败是否属于对齐器无法处理该段文本或语言（可回退到分句时间），
// 而内存/显存不足等资源问题不回退，继续把明确错误交给用户。
func alignerInferenceFailed(root string, err error) bool {
	var ce *msg.CallError
	if !errors.As(err, &ce) || ce.Code != msg.ErrGenerateFailed {
		return false
	}
	body, readErr := os.ReadFile(filepath.Join(root, "logs", "last-inference-error.txt"))
	if readErr == nil {
		lower := strings.ToLower(string(body))
		for _, mark := range []string{"out of memory", "cuda_error_memory_allocation", "failed to allocate", "cannot allocate memory", "insufficient memory"} {
			if strings.Contains(lower, mark) {
				return false
			}
		}
	}
	return true
}

// alignTurns 用识别包里的对齐模型给区分说话人的分句补上逐词时间，返回的时间相对于 speech 开头。
// 一组对不出词（对齐模型不支持这种语言等）时，每句整句作为一个“词”，字幕仍按句分行。
func (w *Workbench) alignTurns(ctx context.Context, s schema.State, model schema.InstalledModel, speech []float32, dir string, turns []engine.SpeakerTurn, progress func(code msg.Code, params msg.Params, done, total int)) ([]engine.AlignedWord, error) {
	var groups [][]engine.SpeakerTurn
	for i, t := range turns {
		if i > 0 && t.End-groups[len(groups)-1][0].Start <= alignWindow {
			groups[len(groups)-1] = append(groups[len(groups)-1], t)
			continue
		}
		groups = append(groups, []engine.SpeakerTurn{t})
	}
	var words []engine.AlignedWord
	part := filepath.Join(dir, "align.wav")
	fallback := func(group []engine.SpeakerTurn) {
		for _, t := range group {
			words = append(words, engine.AlignedWord{Word: t.Text, Start: t.Start, End: t.End})
		}
	}
	for i, group := range groups {
		progress(msg.ActivityAlignText, msg.Params{"done": i + 1, "total": len(groups)}, i, len(groups))
		// 前后各多留 0.2 秒，免得句子时间略窄时切掉字头字尾。
		start := max(0, group[0].Start-.2)
		from, to := min(len(speech), int(start*recognizeRate)), min(len(speech), int((group[len(group)-1].End+.2)*recognizeRate))
		text := ""
		for _, t := range group {
			text = joinSpeech(text, t.Text)
		}
		var aligned []engine.AlignedWord
		lang := ""
		if to-from >= recognizeRate/10 {
			if e := audio.WriteMono(part, speech[from:to], recognizeRate); e != nil {
				return nil, e
			}
			lang = alignLanguage(text)
			if alignSupportedLanguage(text) {
				var e error
				aligned, e = w.engine.AlignWords(ctx, *s.RuntimePath, model, s.Preferences.Backend, part, alignText(text, lang), lang, func(code msg.Code, params msg.Params) { progress(code, params, i, len(groups)) })
				if e != nil {
					if ctx.Err() != nil {
						return nil, ctx.Err()
					}
					if alignerInferenceFailed(w.Store.Root, e) {
						// 对齐器不支持这组文本的语言或无法对齐：这组保留分句时间与说话人，其他组照常对齐。
						diag.Log(w.Store.Root, "transcribe.align_fallback", "group", i, "language", lang, "error", diag.Error(e))
						fallback(group)
						continue
					}
					return nil, e
				}
			}
		}
		// 字幕断句靠词与词之间的标点，对齐结果里和识别模型一样只留词本身。
		aligned = slices.DeleteFunc(aligned, func(a engine.AlignedWord) bool {
			return strings.TrimFunc(a.Word, func(r rune) bool { return unicode.IsPunct(r) || unicode.IsSpace(r) }) == ""
		})
		if len(aligned) == 0 {
			for _, t := range group {
				words = append(words, engine.AlignedWord{Word: t.Text, Start: t.Start, End: t.End})
			}
			continue
		}
		for _, a := range aligned {
			words = append(words, engine.AlignedWord{Word: a.Word, Start: start + a.Start, End: start + a.End})
		}
	}
	return words, nil
}
