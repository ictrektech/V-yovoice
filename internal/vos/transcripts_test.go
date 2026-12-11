package vos

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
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
