package vos

import (
	"bytes"
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"yovoice/internal/audio"
	"yovoice/internal/schema"
)

func TestTranscriptLifecycleAndUserIsolation(t *testing.T) {
	userinfo := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Header.Get("Authorization") {
		case "Bearer alice":
			jsonReply(w, map[string]any{"sub": "alice", "role_code": "user", "enable": 1})
		case "Bearer bob":
			jsonReply(w, map[string]any{"sub": "bob", "role_code": "user", "enable": 1})
		default:
			http.Error(w, "unauthorized", http.StatusUnauthorized)
		}
	}))
	defer userinfo.Close()

	srv := &Server{
		Root:        t.TempDir(),
		Assets:      t.TempDir(),
		UserinfoURL: userinfo.URL,
		Client:      userinfo.Client(),
	}
	defer srv.Close(t.Context())

	rpc := func(token, method string, data any) *httptest.ResponseRecorder {
		body, err := json.Marshal(map[string]any{"method": method, "data": data, "requestId": "0123456789abcdef0123456789abcdef"})
		if err != nil {
			t.Fatal(err)
		}
		req := httptest.NewRequest(http.MethodPost, "/studio-api/call", bytes.NewReader(body))
		req.Header.Set("Authorization", "Bearer "+token)
		rec := httptest.NewRecorder()
		srv.ServeHTTP(rec, req)
		return rec
	}

	audio := []byte("RIFFmockwav")
	rec := rpc("alice", "transcript.create", map[string]any{
		"name":        "meeting",
		"text":        "hello world",
		"language":    "en",
		"duration":    2.5,
		"captions":    []map[string]any{{"start": 0, "end": 2.5, "text": "hello world"}},
		"audioBase64": base64.StdEncoding.EncodeToString(audio),
		"audioExt":    ".wav",
	})
	if rec.Code != http.StatusOK {
		t.Fatalf("transcript.create status=%d body=%s", rec.Code, rec.Body.String())
	}
	var created struct {
		Result schema.Transcript `json:"result"`
		Error  any               `json:"error"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &created); err != nil || created.Error != nil || created.Result.ID == "" {
		t.Fatalf("unexpected create reply: %s", rec.Body.String())
	}
	if created.Result.AudioFile == "" {
		t.Fatal("expected saved audio file")
	}

	// Alice can read and edit her transcript.
	readRec := rpc("alice", "transcript.read", map[string]any{"id": created.Result.ID})
	if readRec.Code != http.StatusOK || !bytes.Contains(readRec.Body.Bytes(), []byte("hello world")) {
		t.Fatalf("unexpected read reply: status=%d body=%s", readRec.Code, readRec.Body.String())
	}
	saveRec := rpc("alice", "transcript.save", map[string]any{
		"id":       created.Result.ID,
		"captions": []map[string]any{{"start": 0, "end": 2.5, "text": "updated line"}},
	})
	if saveRec.Code != http.StatusOK || bytes.Contains(saveRec.Body.Bytes(), []byte(`"error"`)) {
		t.Fatalf("unexpected save reply: status=%d body=%s", saveRec.Code, saveRec.Body.String())
	}
	renameRec := rpc("alice", "transcript.rename", map[string]any{"id": created.Result.ID, "name": "renamed"})
	if renameRec.Code != http.StatusOK || bytes.Contains(renameRec.Body.Bytes(), []byte(`"error"`)) {
		t.Fatalf("unexpected rename reply: status=%d body=%s", renameRec.Code, renameRec.Body.String())
	}

	// Alice can fetch her saved audio; Bob cannot read Alice's transcript or audio.
	mediaReq := httptest.NewRequest(http.MethodGet, "/studio-api/media/outputs/"+created.Result.AudioFile, nil)
	mediaReq.Header.Set("Authorization", "Bearer alice")
	mediaRec := httptest.NewRecorder()
	srv.ServeHTTP(mediaRec, mediaReq)
	if mediaRec.Code != http.StatusOK || !bytes.Equal(mediaRec.Body.Bytes(), audio) {
		t.Fatalf("alice media status=%d body=%q", mediaRec.Code, mediaRec.Body.String())
	}

	bobMediaReq := httptest.NewRequest(http.MethodGet, "/studio-api/media/outputs/"+created.Result.AudioFile, nil)
	bobMediaReq.Header.Set("Authorization", "Bearer bob")
	bobMediaRec := httptest.NewRecorder()
	srv.ServeHTTP(bobMediaRec, bobMediaReq)
	if bobMediaRec.Code != http.StatusNotFound {
		t.Fatalf("expected bob media 404, got %d", bobMediaRec.Code)
	}

	bobRead := rpc("bob", "transcript.read", map[string]any{"id": created.Result.ID})
	if !bytes.Contains(bobRead.Body.Bytes(), []byte(`"error"`)) {
		t.Fatalf("expected bob transcript.read error, got %s", bobRead.Body.String())
	}

	// Ordinary user still cannot call admin-only or desktop-only RPCs.
	for _, blocked := range []string{"model.download", "model.cancel", "speech.transcribe", "model.import"} {
		res := rpc("alice", blocked, map[string]any{"id": "x"})
		if res.Code != http.StatusForbidden {
			t.Fatalf("expected 403 for %s, got %d", blocked, res.Code)
		}
	}

	delRec := rpc("alice", "transcript.delete", map[string]any{"id": created.Result.ID})
	if delRec.Code != http.StatusOK || bytes.Contains(delRec.Body.Bytes(), []byte(`"error"`)) {
		t.Fatalf("unexpected delete reply: status=%d body=%s", delRec.Code, delRec.Body.String())
	}
}

func TestLongTranscriptMedia(t *testing.T) {
	if _, err := audio.Prober(); err != nil {
		t.Skip("需要带 ffprobe 的测试目录")
	}
	userinfo := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		jsonReply(w, map[string]any{"sub": r.Header.Get("Authorization"), "role_code": "user", "enable": 1})
	}))
	defer userinfo.Close()
	server := &Server{Root: t.TempDir(), Assets: t.TempDir(), UserinfoURL: userinfo.URL, Client: userinfo.Client()}
	defer server.Close(t.Context())
	request := func(token, path string, body []byte) *httptest.ResponseRecorder {
		req := httptest.NewRequest("POST", path, bytes.NewReader(body))
		req.Header.Set("Authorization", "Bearer "+token)
		out := httptest.NewRecorder()
		server.ServeHTTP(out, req)
		return out
	}
	created := request("alice", "/studio-api/call", []byte(`{"method":"transcript.create","data":{"name":"meeting","duration":600,"text":"会议"}}`))
	var reply struct{ Result schema.Transcript }
	if json.Unmarshal(created.Body.Bytes(), &reply) != nil || reply.Result.ID == "" {
		t.Fatal(created.Body.String())
	}
	path := "/studio-api/transcript-media?ext=.wav&restore=1&id=" + reply.Result.ID
	if got := request("bob", path, nil); got.Code != 404 {
		t.Fatalf("跨用户写入 %d", got.Code)
	}
	if got := request("alice", path, []byte("invalid")); got.Code != 422 {
		t.Fatalf("无效媒体 %d", got.Code)
	}
	// 600 秒 16 kHz 单声道 PCM，超过旧的 15 MiB 内嵌上限。
	wav := make([]byte, 44+600*32000)
	copy(wav, "RIFF....WAVEfmt ")
	copy(wav[36:], "data")
	for offset, value := range map[int]int{4: len(wav) - 8, 16: 16, 20: 65537, 24: 16000, 28: 32000, 32: 16<<16 | 2, 40: len(wav) - 44} {
		binary.LittleEndian.PutUint32(wav[offset:], uint32(value))
	}
	result := request("alice", path, wav)
	var saved schema.Transcript
	if result.Code != 200 || json.Unmarshal(result.Body.Bytes(), &saved) != nil || saved.AudioFile == "" {
		t.Fatalf("保存失败 %d %s", result.Code, result.Body.String())
	}
	if got := request("alice", path, nil); got.Code != 409 {
		t.Fatalf("重复补录 %d", got.Code)
	}
}

// 浏览器默认使用 WebM。相同录音重复导出必须生成相同字节，避免被误判为更换音频。
func TestBrowserRecordingStableExport(t *testing.T) {
	converter, err := audio.Converter()
	if err != nil {
		t.Skip("需要带 ffmpeg 的测试目录")
	}
	source := filepath.Join(t.TempDir(), "sample.webm")
	if err = exec.Command(converter, "-loglevel", "error", "-f", "lavfi", "-i", "sine=duration=1", "-c:a", "libopus", source).Run(); err != nil {
		t.Fatal(err)
	}
	export := func() []byte {
		path, ext, e := prepareTranscriptAudio(t.Context(), source, ".webm", 1, true)
		if e != nil || ext != ".ogg" {
			t.Fatalf("音频转换 %s %v", ext, e)
		}
		data, e := os.ReadFile(path)
		if e != nil || !bytes.HasPrefix(data, []byte("OggS")) {
			t.Fatal("无效 OGG")
		}
		return data
	}
	if !bytes.Equal(export(), export()) {
		t.Fatal("重复导出结果不同")
	}
	if _, _, err = prepareTranscriptAudio(t.Context(), source, ".webm", 120, true); err == nil {
		t.Fatal("时长不匹配")
	}
}
