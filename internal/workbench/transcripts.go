package workbench

import (
	"encoding/json"
	"math"
	"os"
	"slices"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
	"yovoice/internal/diag"
	"yovoice/internal/msg"
	"yovoice/internal/platform"
	"yovoice/internal/schema"
)

// 一份转写最多保存的字幕行数与每行字数：1 小时的音频按句分行约一两千行，留足余量。
const maxTranscriptCaptions, maxCaptionRunes = 20000, 1000

// saveTranscript 保存字幕和实际送去转写的原始音轨，成功后接管音频文件；record.AudioFile 是音轨保存的文件名。
// record.VideoFile 不为空时把 video 一并移入 outputs 供预览；视频只是附带的，移动失败时去掉该字段照常保存。
// 新记录在一次状态更新里加到最前面，与生成结果写入历史一样不需要编辑锁。
func (w *Workbench) saveTranscript(record schema.Transcript, content schema.TranscriptContent, upload, video string) error {
	data, e := json.Marshal(content)
	if e != nil {
		return e
	}
	record.FileName = record.ID + ".json"
	record.Excerpt = transcriptExcerpt([]string{content.Text})
	path, e := w.Store.MediaPath("outputs", record.FileName)
	if e != nil {
		return e
	}
	if e = platform.WriteFileAtomic(path, data, 0600); e != nil {
		return e
	}
	saved := []string{path}
	rollback := func() {
		for _, p := range saved {
			_ = os.Remove(p)
		}
	}
	target, e := w.Store.MediaPath("outputs", record.AudioFile)
	if e == nil {
		e = os.Rename(upload, target)
	}
	if e != nil {
		rollback()
		return e
	}
	saved = append(saved, target)
	if record.VideoFile != "" {
		target, e := w.Store.MediaPath("outputs", record.VideoFile)
		if e == nil {
			e = os.Rename(video, target)
		}
		if e != nil {
			diag.Log(w.Store.Root, "transcript.video_skipped", "error", diag.Error(e))
			record.VideoFile = ""
		} else {
			saved = append(saved, target)
		}
	}
	e = w.Store.Update(func(s *schema.State) { s.Transcripts = append([]schema.Transcript{record}, s.Transcripts...) }, true)
	if e != nil {
		rollback()
	}
	return e
}

// transcript 返回指定的转写记录与字幕文件路径。
func (w *Workbench) transcript(id string) (schema.Transcript, string, error) {
	if !schema.ValidID(id) {
		return schema.Transcript{}, "", msg.Err(msg.ErrRequestInvalid, nil)
	}
	s := w.Store.Read()
	i := slices.IndexFunc(s.Transcripts, func(t schema.Transcript) bool { return t.ID == id })
	if i < 0 {
		return schema.Transcript{}, "", msg.Err(msg.ErrTranscriptMissing, nil)
	}
	path, e := w.Store.MediaPath("outputs", s.Transcripts[i].FileName)
	return s.Transcripts[i], path, e
}

// ReadTranscript 读取一份转写的字幕内容。
// 还没编辑过的转写（Captions 为 nil）按当前设置的断句规则从逐词时间分行，并给每行标上重叠最多的说话人。
func (w *Workbench) ReadTranscript(id string) (schema.TranscriptContent, error) {
	_, path, e := w.transcript(id)
	if e != nil {
		return schema.TranscriptContent{}, e
	}
	content, e := readTranscriptFile(path)
	if e == nil && content.Captions == nil {
		content.Captions = initialTranscriptCaptions(content, w.Store.Read().Preferences.Transcribe)
	}
	if e == nil {
		content.Captions, content.SpeakerNames = canonicalizeSpeakers(content.Captions, effectiveSpeakerNames(content.SpeakerNames, content.Captions))
	}
	return content, e
}

// initialTranscriptCaptions 为尚未保存过字幕的转写分行：有逐词时间时沿用按设置规则分出的行并逐行标注说话人；
// 没有逐词时间的（如外部转写）优先按原始分句或原文换行并标注说话人。
func initialTranscriptCaptions(content schema.TranscriptContent, settings *schema.TranscribeSettings) []schema.TranscriptCaption {
	captions := []schema.TranscriptCaption{}
	if len(content.Words) > 0 {
		for _, line := range schema.WordCaptions(content.Text, content.Words, settings.CaptionRules()) {
			caption := schema.TranscriptCaption{Start: line.Start, End: line.End, Text: line.Text}
			if speaker := schema.TurnSpeaker(content.Speakers, line.Start, line.End); speaker != "" {
				caption.Speaker = speaker
			}
			captions = append(captions, caption)
		}
		return captions
	}
	lines := make([]string, 0)
	for _, line := range strings.Split(content.Text, "\n") {
		if text := strings.TrimSpace(line); text != "" {
			lines = append(lines, text)
		}
	}
	turns := content.Speakers
	for i, text := range lines {
		caption := schema.TranscriptCaption{Text: text}
		if len(turns) == len(lines) {
			caption.Start, caption.End, caption.Speaker = turns[i].Start, max(turns[i].Start, turns[i].End), turns[i].Speaker
		} else if len(turns) > 0 {
			turn := turns[min(i*len(turns)/max(1, len(lines)), len(turns)-1)]
			caption.Start, caption.End = turn.Start, max(turn.Start, turn.End)
			caption.Speaker = schema.TurnSpeaker(turns, caption.Start, caption.End)
		}
		captions = append(captions, caption)
	}
	return captions
}

// cleanSpeakerName 按 Q35 清理说话人名称：首尾去空白、连续空白折叠、保留确认后的大小写。
func cleanSpeakerName(name string) string {
	return strings.Join(strings.Fields(strings.ReplaceAll(name, "\u00a0", " ")), " ")
}

func validSpeakerName(name string) bool {
	return name != "" && len(name) <= 64 && !strings.ContainsAny(name, "\r\n")
}

func speakerKey(name string) string {
	// Q35：只忽略英文字母大小写，与前端 speaker-dialog.tsx 的 key() 一致。
	cleaned := []byte(cleanSpeakerName(name))
	for i, b := range cleaned {
		if b >= 'A' && b <= 'Z' {
			cleaned[i] = b + ('a' - 'A')
		}
	}
	return string(cleaned)
}

// normalizeSpeakerNames 清理名字列表并去重：先出现的大小写保留，等价重名只保留第一个。
func normalizeSpeakerNames(names []string) ([]string, error) {
	if len(names) > maxTranscriptCaptions {
		return nil, msg.Err(msg.ErrRequestInvalid, nil)
	}
	out := make([]string, 0, len(names))
	seen := map[string]bool{}
	for _, raw := range names {
		if strings.ContainsAny(raw, "\r\n") || strings.TrimSpace(raw) == "" {
			return nil, msg.Err(msg.ErrRequestInvalid, nil)
		}
		name := cleanSpeakerName(raw)
		if !validSpeakerName(name) {
			return nil, msg.Err(msg.ErrRequestInvalid, nil)
		}
		key := speakerKey(name)
		if !seen[key] {
			seen[key] = true
			out = append(out, name)
		}
	}
	return out, nil
}

func effectiveSpeakerNames(saved []string, captions []schema.TranscriptCaption) []string {
	names := make([]string, 0, len(saved))
	seen := map[string]bool{}
	add := func(raw string) {
		name := cleanSpeakerName(raw)
		if !validSpeakerName(name) || seen[speakerKey(name)] {
			return
		}
		seen[speakerKey(name)] = true
		names = append(names, name)
	}
	for _, name := range saved {
		add(name)
	}
	for _, c := range captions {
		add(c.Speaker)
	}
	return names
}

// canonicalizeSpeakers 把字幕里的说话人名称与名单对齐（仅大小写或多余空白不同的归并到名单里的写法），
// 同时把直接写到字幕里但名单漏掉的说话人补进名单，保证重开后名字与改派一致。
func canonicalizeSpeakers(captions []schema.TranscriptCaption, names []string) ([]schema.TranscriptCaption, []string) {
	canon := make(map[string]string, len(names))
	outNames := make([]string, 0, len(names))
	lookup := func(raw string) string {
		name := cleanSpeakerName(raw)
		key := speakerKey(name)
		if existing, ok := canon[key]; ok {
			return existing
		}
		if validSpeakerName(name) {
			canon[key] = name
			outNames = append(outNames, name)
		}
		return name
	}
	for _, name := range names {
		lookup(name)
	}
	out := slices.Clone(captions)
	for i := range out {
		if out[i].Speaker != "" {
			out[i].Speaker = lookup(out[i].Speaker)
		}
	}
	return out, outNames
}

func readTranscriptFile(path string) (schema.TranscriptContent, error) {
	var content schema.TranscriptContent
	data, e := os.ReadFile(path)
	if os.IsNotExist(e) {
		return content, msg.Err(msg.ErrTranscriptMissing, nil)
	}
	if e != nil {
		return content, e
	}
	if json.Unmarshal(data, &content) != nil {
		return content, msg.Err(msg.ErrTranscriptMissing, nil)
	}
	if content.Words == nil {
		content.Words = []schema.LyricWord{}
	}
	return content, nil
}

// SaveTranscript 保存编辑后的字幕：开始时间按顺序不减，结束不早于开始，不超过音频时长；原文与逐词时间保持不变。
func (w *Workbench) SaveTranscript(id string, captions []schema.TranscriptCaption) error {
	return w.SaveTranscriptWithNames(id, captions, nil)
}

// SaveTranscriptWithNames 同时写入未分配字幕的新说话人，原始发言保持不变。
func (w *Workbench) SaveTranscriptWithNames(id string, captions []schema.TranscriptCaption, names []string) error {
	w.edit.Lock()
	defer w.edit.Unlock()
	record, path, e := w.transcript(id)
	if e != nil {
		return e
	}
	cleanNames, e := normalizeSpeakerNames(names)
	if e != nil {
		return msg.Err(msg.ErrRequestInvalid, nil)
	}
	if len(captions) > maxTranscriptCaptions {
		return msg.Err(msg.ErrRequestInvalid, nil)
	}
	for i, c := range captions {
		if math.IsNaN(c.Start) || math.IsNaN(c.End) || math.IsInf(c.Start, 0) || math.IsInf(c.End, 0) || c.Start < 0 || c.End < c.Start || c.End > record.Duration+1 ||
			(i > 0 && c.Start < captions[i-1].Start) || utf8.RuneCountInString(c.Text) > maxCaptionRunes ||
			strings.ContainsAny(c.Speaker, "\r\n") || (c.Speaker != "" && !validSpeakerName(cleanSpeakerName(c.Speaker))) {
			return msg.Err(msg.ErrRequestInvalid, nil)
		}
	}
	content, e := readTranscriptFile(path)
	if e != nil {
		return e
	}
	baseNames := cleanNames
	if names == nil {
		baseNames = content.SpeakerNames
	}
	captions, cleanNames = canonicalizeSpeakers(captions, effectiveSpeakerNames(baseNames, captions))
	// 全部删光也要记下来，免得再打开时又按逐词时间重新分行。
	content.SpeakerNames = cleanNames
	content.Captions = slices.Clone(captions)
	if content.Captions == nil {
		content.Captions = []schema.TranscriptCaption{}
	}
	data, e := json.Marshal(content)
	if e != nil {
		return e
	}
	if e = platform.WriteFileAtomic(path, data, 0600); e != nil {
		return e
	}
	now := time.Now().UTC()
	texts := make([]string, len(captions))
	for i, c := range captions {
		texts[i] = c.Text
	}
	excerpt := transcriptExcerpt(texts)
	return w.Store.Update(func(s *schema.State) {
		for i := range s.Transcripts {
			if s.Transcripts[i].ID == id {
				s.Transcripts[i].UpdatedAt = &now
				s.Transcripts[i].Excerpt = excerpt
			}
		}
	}, true)
}

// RenameTranscript 修改转写记录的名称，也是导出字幕时的默认文件名。
func (w *Workbench) RenameTranscript(id, name string) error {
	w.edit.Lock()
	defer w.edit.Unlock()
	if _, _, e := w.transcript(id); e != nil {
		return e
	}
	name = strings.TrimSpace(name)
	if schema.TextLen(name) < 1 || schema.TextLen(name) > 120 || strings.ContainsFunc(name, unicode.IsControl) {
		return msg.Err(msg.ErrNameLength, nil)
	}
	return w.Store.Update(func(s *schema.State) {
		for i := range s.Transcripts {
			if s.Transcripts[i].ID == id {
				s.Transcripts[i].Name = name
			}
		}
	}, true)
}

// DeleteTranscript 删除转写记录及其字幕文件、原音频和原视频。
func (w *Workbench) DeleteTranscript(id string) error {
	w.edit.Lock()
	defer w.edit.Unlock()
	record, _, e := w.transcript(id)
	if e != nil {
		return e
	}
	if e = w.Store.Update(func(s *schema.State) {
		s.Transcripts = slices.DeleteFunc(s.Transcripts, func(t schema.Transcript) bool { return t.ID == id })
	}, true); e != nil {
		return e
	}
	w.deleteUnreferenced("outputs", []string{record.FileName, record.AudioFile, record.VideoFile}, nil)
	return nil
}

// 摘录最多保留的字数。
const excerptRunes = 80

// transcriptExcerpt 取字幕开头的一段做摘录：各行相连，英文等以字母结尾与开头的行之间加空格，超出部分截掉。
func transcriptExcerpt(texts []string) string {
	var b strings.Builder
	last := rune(0)
	for _, text := range texts {
		text = strings.Join(strings.Fields(text), " ")
		if text == "" {
			continue
		}
		first, _ := utf8.DecodeRuneInString(text)
		if last != 0 && (last < utf8.RuneSelf || first < utf8.RuneSelf) && !unicode.IsSpace(last) {
			b.WriteByte(' ')
		}
		b.WriteString(text)
		last, _ = utf8.DecodeLastRuneInString(text)
		if utf8.RuneCountInString(b.String()) >= excerptRunes {
			break
		}
	}
	runes := []rune(b.String())
	if len(runes) > excerptRunes {
		return strings.TrimSpace(string(runes[:excerptRunes])) + "…"
	}
	return string(runes)
}
