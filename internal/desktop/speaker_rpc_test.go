package desktop

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
	"yovoice/internal/msg"
	"yovoice/internal/schema"
	"yovoice/internal/workbench"
)

func TestDesktopSpeakerSaveAndCaptionsFormatRPC(t *testing.T) {
	w, err := workbench.New(t.TempDir())
	must(t, err)
	defer w.Close()
	id := schema.NewID()
	content := schema.TranscriptContent{
		Text:     "你好。\n哈喽。",
		Speakers: []schema.TranscriptTurn{{Speaker: "S01", Start: 0, End: 2}, {Speaker: "S02", Start: 2.5, End: 5}},
	}
	raw, err := json.Marshal(content)
	must(t, err)
	must(t, os.WriteFile(filepath.Join(w.Store.Root, "outputs", id+".json"), raw, 0600))
	must(t, w.Store.Update(func(s *schema.State) {
		s.Transcripts = append(s.Transcripts, schema.Transcript{ID: id, Name: "会议", Duration: 5, FileName: id + ".json", CreatedAt: time.Now().UTC()})
	}, true))

	call := func(method, body string) (any, error) {
		return Call(context.Background(), w, method, json.RawMessage(body))
	}
	// 新版桌面携带 speakerNames 保存改名合并结果。
	_, err = call("transcript.save", `{"id":"`+id+`","captions":[{"start":0,"end":2,"text":"你好。","speaker":"张三"},{"start":2.5,"end":5,"text":"哈喽。","speaker":"李四"}],"speakerNames":["张三","李四"]}`)
	must(t, err)
	got, err := w.ReadTranscript(id)
	must(t, err)
	if len(got.Speakers) != 2 || got.Speakers[1].Speaker != "S02" || strings.Join(got.SpeakerNames, ",") != "张三,李四" {
		t.Fatalf("桌面保存后原始归属或名单不符：%+v", got)
	}
	// 旧版桌面不传 speakerNames 也能正常保存字幕且保留已存名单。
	_, err = call("transcript.save", `{"id":"`+id+`","captions":[{"start":0,"end":2,"text":"你好。","speaker":"张三"}]}`)
	must(t, err)
	got, err = w.ReadTranscript(id)
	must(t, err)
	if len(got.Captions) != 1 || got.Captions[0].Speaker != "张三" || len(got.Speakers) != 2 || strings.Join(got.SpeakerNames, ",") != "张三,李四" {
		t.Fatalf("兼容旧版保存时名单或原始归属丢失：%+v", got)
	}
	// 非法 speakerNames（换行）拒绝。
	_, err = call("transcript.save", `{"id":"`+id+`","captions":[],"speakerNames":["a\nb"]}`)
	if ce, ok := err.(*msg.CallError); !ok || ce.Code != msg.ErrRequestInvalid {
		t.Fatalf("非法 speakerNames 未拒绝：%v", err)
	}
	// captions.format 导出改名后的名称。
	out, err := call("captions.format", `{"captions":[{"start":0,"end":1.25,"text":"你好","speaker":"张三"}],"format":"srt","speaker":true}`)
	must(t, err)
	if out.(string) != "1\n00:00:00,000 --> 00:00:01,250\n张三: 你好\n" {
		t.Fatalf("captions.format 导出错误：%q", out)
	}
	// preferences.save 允许 180 分钟，拒绝 181 分钟。
	_, err = call("preferences.save", `{"backend":"cpu","downloadSource":"modelscope","transcribe":{"maxMinutes":180},"uiLocale":"zh-CN"}`)
	must(t, err)
	if w.Store.Read().Preferences.Transcribe.Minutes() != 180 {
		t.Fatal("桌面 180 分钟设置未生效")
	}
	_, err = call("preferences.save", `{"backend":"cpu","downloadSource":"modelscope","transcribe":{"maxMinutes":181},"uiLocale":"zh-CN"}`)
	if ce, ok := err.(*msg.CallError); !ok || ce.Code != msg.ErrRequestInvalid {
		t.Fatalf("桌面 181 分钟未拒绝：%v", err)
	}
}
