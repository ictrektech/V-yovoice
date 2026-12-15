package vos

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"math"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
	"yovoice/internal/audio"
	"yovoice/internal/platform"
	"yovoice/internal/schema"
	"yovoice/internal/workbench"
)

// 大文件独立流式保存。校对稿已落盘，即使媒体写入失败也能单独补充。
func attachTranscriptMedia(out http.ResponseWriter, r *http.Request, w *workbench.Workbench) {
	id := r.URL.Query().Get("id")
	var record schema.Transcript
	for _, item := range w.Store.Read().Transcripts {
		if item.ID == id {
			record = item
			break
		}
	}
	if record.ID == "" {
		http.NotFound(out, r)
		return
	}
	if record.AudioFile != "" {
		existing, e := w.Store.MediaPath("outputs", record.AudioFile)
		if e != nil {
			http.Error(out, "invalid path", 409)
			return
		}
		if _, e = os.Stat(existing); !os.IsNotExist(e) {
			http.Error(out, "already attached", 409)
			return
		}
	}
	dir := filepath.Join(w.Store.Root, "outputs")
	src, err := os.CreateTemp(dir, ".recording-*")
	if err != nil {
		http.Error(out, "storage", 507)
		return
	}
	defer os.Remove(src.Name())
	n, err := io.Copy(src, http.MaxBytesReader(out, r.Body, 500<<20))
	closeErr := src.Close()
	var tooLarge *http.MaxBytesError
	if errors.As(err, &tooLarge) {
		http.Error(out, "upload", 413)
		return
	}
	if n == 0 && err == nil {
		http.Error(out, "empty", 422)
		return
	}
	if err != nil || closeErr != nil {
		http.Error(out, "storage", 507)
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 15*time.Minute)
	defer cancel()
	ext := strings.ToLower(r.URL.Query().Get("ext"))
	prepared, ext, err := prepareTranscriptAudio(ctx, src.Name(), ext, record.Duration, r.URL.Query().Get("restore") == "1")
	if err != nil {
		http.Error(out, "invalid audio", 422)
		return
	}
	defer os.Remove(prepared)
	name := schema.NewID() + ext
	dest, err := w.Store.MediaPath("outputs", name)
	if err != nil || os.Rename(prepared, dest) != nil {
		http.Error(out, "storage", 507)
		return
	}
	platform.SyncDir(dir)
	attached := false
	err = w.Store.Update(func(state *schema.State) {
		for i := range state.Transcripts {
			t := &state.Transcripts[i]
			if t.ID == id && t.AudioFile == record.AudioFile {
				t.AudioFile = name
				record = *t
				attached = true
				break
			}
		}
	}, true)
	if err != nil || !attached {
		_ = os.Remove(dest)
		http.Error(out, "not attached", 409)
		return
	}
	jsonReply(out, record)
}

// 保留可直接回听的音频。视频和浏览器录音只取音轨，避免把画面发给知识库。
func prepareTranscriptAudio(ctx context.Context, path, ext string, duration float64, restore bool) (string, string, error) {
	probe, err := audio.Prober()
	if err != nil {
		return "", "", err
	}
	input := []string{"-v", "error", "-protocol_whitelist", "file", "-format_whitelist", "wav,mp3,mov,aac,flac,ogg,aiff,asf,matroska,webm", "-i", path}
	data, err := exec.CommandContext(ctx, probe, append(input, "-show_entries", "stream=codec_type:format=duration,format_name", "-of", "json")...).Output()
	if err != nil {
		return "", "", err
	}
	var info struct {
		Streams []struct {
			Type string `json:"codec_type"`
		}
		Format struct {
			Duration string
			Name     string `json:"format_name"`
		}
	}
	if json.Unmarshal(data, &info) != nil {
		return "", "", os.ErrInvalid
	}
	hasAudio, video := false, false
	for _, s := range info.Streams {
		hasAudio = hasAudio || s.Type == "audio"
		video = video || s.Type == "video"
	}
	length, _ := strconv.ParseFloat(info.Format.Duration, 64)
	if !hasAudio || (restore && duration > 0 && length > 0 && math.Abs(length-duration) > math.Max(3, duration*0.01)) {
		return "", "", os.ErrInvalid
	}
	if !video {
		for _, format := range []string{"wav", "mp3", "flac", "ogg"} {
			if info.Format.Name == format {
				return path, "." + format, nil
			}
		}
		if ext == ".m4a" && strings.HasPrefix(info.Format.Name, "mov,") {
			return path, ext, nil
		}
	}
	converter, err := audio.Converter()
	if err != nil {
		return "", "", err
	}
	tmp, e := os.CreateTemp(filepath.Dir(path), ".audio-*.ogg")
	if e != nil {
		return "", "", e
	}
	output := tmp.Name()
	if e = tmp.Close(); e != nil {
		_ = os.Remove(output)
		return "", "", e
	}
	args := append([]string{"-nostdin"}, input...)
	args = append(args, "-y", "-fflags", "+bitexact", "-map", "0:a:0", "-vn", "-map_metadata", "-1", "-c:a", "libopus", "-b:a", "64k", output)
	if err = exec.CommandContext(ctx, converter, args...).Run(); err != nil {
		_ = os.Remove(output)
		return "", "", err
	}
	return output, ".ogg", nil
}
