package vos

import (
	"encoding/base64"
	"encoding/json"
	"os"
	"strings"
	"time"
	"yovoice/internal/msg"
	"yovoice/internal/platform"
	"yovoice/internal/schema"
	"yovoice/internal/workbench"
)

const (
	maxVosTranscriptAudioBytes = 18 << 20
	maxVosTranscriptCaptions   = 20000
	maxVosTranscriptLineRunes  = 1000
)

var allowedTranscriptAudioExt = map[string]bool{
	".wav": true, ".mp3": true, ".m4a": true, ".aac": true,
	".flac": true, ".ogg": true, ".opus": true, ".webm": true,
}

type createTranscriptInput struct {
	Name        string                     `json:"name"`
	Text        string                     `json:"text"`
	Language    string                     `json:"language"`
	Duration    float64                    `json:"duration"`
	Words       []schema.LyricWord         `json:"words"`
	Captions    []schema.TranscriptCaption `json:"captions"`
	AudioBase64 string                     `json:"audioBase64"`
	AudioExt    string                     `json:"audioExt"`
}

// createTranscript 将 VOS 端完成的语音转写结果持久化到当前用户隔离的工作台存储中。
func createTranscript(w *workbench.Workbench, raw json.RawMessage) (schema.Transcript, error) {
	var in createTranscriptInput
	if err := json.Unmarshal(raw, &in); err != nil {
		return schema.Transcript{}, msg.Err(msg.ErrRequestInvalid, nil)
	}
	if len(in.Captions) > maxVosTranscriptCaptions {
		return schema.Transcript{}, msg.Err(msg.ErrRequestInvalid, nil)
	}
	captions := make([]schema.TranscriptCaption, 0, len(in.Captions))
	for _, c := range in.Captions {
		text := strings.TrimSpace(c.Text)
		if text == "" {
			continue
		}
		if schema.TextLen(text) > maxVosTranscriptLineRunes {
			return schema.Transcript{}, msg.Err(msg.ErrRequestInvalid, nil)
		}
		start, end := c.Start, c.End
		if start < 0 {
			start = 0
		}
		if end < start {
			end = start
		}
		captions = append(captions, schema.TranscriptCaption{Start: start, End: end, Text: text})
	}
	words := in.Words
	if words == nil {
		words = []schema.LyricWord{}
	}
	text := strings.TrimSpace(in.Text)
	if text == "" && len(captions) > 0 {
		parts := make([]string, len(captions))
		for i, c := range captions {
			parts[i] = c.Text
		}
		text = strings.Join(parts, "\n")
	}
	content := schema.TranscriptContent{
		Text:     text,
		Words:    words,
		Captions: captions,
	}
	data, err := json.Marshal(content)
	if err != nil {
		return schema.Transcript{}, err
	}

	id := schema.NewID()
	name := strings.TrimSpace(in.Name)
	if schema.TextLen(name) > 120 {
		name = string([]rune(name)[:120])
	}
	record := schema.Transcript{
		ID:        id,
		Name:      name,
		Language:  strings.TrimSpace(in.Language),
		Duration:  max(in.Duration, 0),
		FileName:  id + ".json",
		Excerpt:   buildExcerpt(text),
		CreatedAt: time.Now().UTC(),
	}

	jsonPath, err := w.Store.MediaPath("outputs", record.FileName)
	if err != nil {
		return schema.Transcript{}, err
	}
	if err = platform.WriteFileAtomic(jsonPath, data, 0600); err != nil {
		return schema.Transcript{}, err
	}
	saved := []string{jsonPath}
	rollback := func() {
		for _, p := range saved {
			_ = os.Remove(p)
		}
	}

	if in.AudioBase64 != "" {
		ext := strings.ToLower(strings.TrimSpace(in.AudioExt))
		if !allowedTranscriptAudioExt[ext] {
			ext = ".wav"
		}
		audioBytes, err := base64.StdEncoding.DecodeString(in.AudioBase64)
		if err != nil || len(audioBytes) == 0 || len(audioBytes) > maxVosTranscriptAudioBytes {
			rollback()
			return schema.Transcript{}, msg.Err(msg.ErrRequestInvalid, nil)
		}
		audioFile := id + ext
		audioPath, err := w.Store.MediaPath("outputs", audioFile)
		if err != nil {
			rollback()
			return schema.Transcript{}, err
		}
		if err = platform.WriteFileAtomic(audioPath, audioBytes, 0600); err != nil {
			rollback()
			return schema.Transcript{}, err
		}
		saved = append(saved, audioPath)
		record.AudioFile = audioFile
	}

	if err = w.Store.Update(func(s *schema.State) {
		s.Transcripts = append([]schema.Transcript{record}, s.Transcripts...)
	}, true); err != nil {
		rollback()
		return schema.Transcript{}, err
	}
	return record, nil
}

func buildExcerpt(text string) string {
	collapsed := strings.Join(strings.Fields(text), " ")
	runes := []rune(collapsed)
	if len(runes) <= 80 {
		return collapsed
	}
	return string(runes[:80]) + "…"
}
