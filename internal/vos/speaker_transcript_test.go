package vos

import (
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"
	"yovoice/internal/msg"
	"yovoice/internal/schema"
)

func TestVosPreferencesMaxMinutesLimits(t *testing.T) {
	s := testServer(t)
	save := func(body string) *httptest.ResponseRecorder {
		return rpc(s, "alice", "preferences.save", body)
	}
	ok := func(rec *httptest.ResponseRecorder) bool {
		return rec.Code == 200 && !strings.Contains(rec.Body.String(), `"error"`)
	}
	// 省略 uiLocale 时沿用已存语言，不因空字符串报错。
	if rec := save(`{"transcribe":{"maxMinutes":120}}`); !ok(rec) {
		t.Fatalf("仅设置 120 分钟失败：%s", rec.Body.String())
	}
	var state struct {
		Result struct {
			State schema.State `json:"state"`
		} `json:"result"`
	}
	stateRec := rpc(s, "alice", "state.get", "{}")
	if json.Unmarshal(stateRec.Body.Bytes(), &state) != nil {
		t.Fatal(stateRec.Body.String())
	}
	if state.Result.State.Preferences.Transcribe == nil || state.Result.State.Preferences.Transcribe.MaxMinutes != 120 || state.Result.State.Preferences.UiLocale != schema.UiLocaleZhCN {
		t.Fatalf("设置未正确保存：%+v", state.Result.State.Preferences)
	}
	// 越界 maxMinutes、修改其他转写限制或非法语言均拒绝，且不覆盖已保存的 120。
	for _, body := range []string{
		`{"transcribe":{"maxMinutes":181}}`,
		`{"transcribe":{"maxMinutes":-3}}`,
		`{"transcribe":{"maxMinutes":120,"isolateVocals":true}}`,
		`{"transcribe":{"maxFileMB":999999}}`,
		`{"uiLocale":"not-a-locale","transcribe":{"maxMinutes":90}}`,
	} {
		if rec := save(body); !strings.Contains(rec.Body.String(), `"error"`) {
			t.Fatalf("非法设置未拒绝：%s", body)
		}
	}
	// 非整数 maxMinutes 因 JSON 反序列化到 int 失败而拒绝。
	if rec := save(`{"transcribe":{"maxMinutes":60.5}}`); !strings.Contains(rec.Body.String(), `"error"`) {
		t.Fatalf("非整数 maxMinutes 未拒绝：%s", rec.Body.String())
	}
	if rec := save(`{"uiLocale":"en","transcribe":{"maxMinutes":0}}`); !ok(rec) {
		t.Fatalf("恢复默认失败：%s", rec.Body.String())
	}
}

func TestVosCreateTranscriptPreservesSpeakersAndExport(t *testing.T) {
	s := testServer(t)
	createBody := map[string]any{
		"name":     "访谈",
		"text":     "你好。\n\n哈喽。",
		"duration": 5,
		"captions": []map[string]any{
			{"start": 0, "end": 2, "text": "你好。", "speaker": "S01"},
			{"start": 2.5, "end": 5, "text": "哈喽。", "speaker": "S02"},
		},
	}
	created := rpc(s, "alice", "transcript.create", string(mustJSON(t, createBody)))
	var rec schema.Transcript
	unmarshalRPCResult(t, created, &rec)
	id := rec.ID

	read := rpc(s, "alice", "transcript.read", `{"id":"`+id+`"}`)
	var content schema.TranscriptContent
	unmarshalRPCResult(t, read, &content)
	if len(content.Speakers) != 2 || content.Speakers[0].Speaker != "S01" || strings.Join(content.SpeakerNames, ",") != "S01,S02" {
		t.Fatalf("创建时未保留原始说话人：%+v", content)
	}

	// 改名合并后保存并重新读取：原始归属仍在，当前归属与说话人名单与校对结果一致。
	saveBody := map[string]any{
		"id":           id,
		"captions":     []map[string]any{{"start": 0, "end": 2, "text": "你好。", "speaker": "张三"}, {"start": 2.5, "end": 5, "text": "哈喽。", "speaker": "张三"}},
		"speakerNames": []string{"张三"},
	}
	saved := rpc(s, "alice", "transcript.save", string(mustJSON(t, saveBody)))
	if strings.Contains(saved.Body.String(), `"error"`) {
		t.Fatalf("保存失败：%s", saved.Body.String())
	}
	again := rpc(s, "alice", "transcript.read", `{"id":"`+id+`"}`)
	var edited schema.TranscriptContent
	unmarshalRPCResult(t, again, &edited)
	if len(edited.Speakers) != 2 || edited.Speakers[1].Speaker != "S02" || len(edited.Captions) != 2 || edited.Captions[0].Speaker != "张三" {
		t.Fatalf("改名合并后原始归属丢失：%+v", edited)
	}

	// 导出使用校对后的名称，WebVTT 特殊字符转义，未分配行不加名字。
	srt := rpc(s, "alice", "captions.format", `{"captions":[{"start":0,"end":2,"text":"你好","speaker":"张三"},{"start":2.5,"end":5,"text":"未分配"}],"format":"srt","speaker":true}`)
	var srtText string
	unmarshalRPCResult(t, srt, &srtText)
	if !strings.Contains(srtText, "张三: 你好") || strings.Contains(srtText, "S01") {
		t.Fatalf("SRT 导出未用校对名称：%q", srtText)
	}
	vtt := rpc(s, "alice", "captions.format", `{"captions":[{"start":0,"end":2,"text":"<你好>","speaker":"A&B"}],"format":"vtt","speaker":true}`)
	var vttText string
	unmarshalRPCResult(t, vtt, &vttText)
	if vttText != "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\n<v A&amp;B>&lt;你好&gt;\n" {
		t.Fatalf("VTT 导出或转义错误：%q", vttText)
	}

	// 非法说话人名称（换行、超 64 UTF-8 字节）在创建与保存时均被拒绝。
	for _, body := range []string{
		`{"name":"bad","captions":[{"start":0,"end":1,"text":"a","speaker":"a\nb"}]}`,
		`{"name":"bad","captions":[{"start":0,"end":1,"text":"a","speaker":"` + strings.Repeat("名", 22) + `"}]}`,
	} {
		w := rpc(s, "alice", "transcript.create", body)
		if !strings.Contains(w.Body.String(), string(msg.ErrRequestInvalid)) {
			t.Fatalf("非法说话人创建未拒绝：%s", w.Body.String())
		}
	}
	badSave := rpc(s, "alice", "transcript.save", `{"id":"`+id+`","captions":[{"start":0,"end":1,"text":"x","speaker":"a\nb"}]}`)
	if !strings.Contains(badSave.Body.String(), string(msg.ErrRequestInvalid)) {
		t.Fatalf("非法说话人保存未拒绝：%s", badSave.Body.String())
	}
}

func mustJSON(t *testing.T, v any) []byte {
	t.Helper()
	b, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func unmarshalRPCResult(t *testing.T, rec *httptest.ResponseRecorder, target any) {
	t.Helper()
	var envelope struct {
		Result json.RawMessage `json:"result"`
		Error  any             `json:"error"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &envelope); err != nil || envelope.Error != nil {
		t.Fatalf("RPC 失败：%v %s", err, rec.Body.String())
	}
	if err := json.Unmarshal(envelope.Result, target); err != nil {
		t.Fatalf("解析结果失败：%v %s", err, envelope.Result)
	}
}
