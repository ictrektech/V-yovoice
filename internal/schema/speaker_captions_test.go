package schema

import (
	"strings"
	"testing"
)

func TestTurnSpeakerOverlapAndTieRules(t *testing.T) {
	turns := []TranscriptTurn{
		{Speaker: "S01", Start: 10, End: 20},
		{Speaker: "S02", Start: 2, End: 8},
		{Speaker: "S03", Start: 0, End: 6},
	}
	// 未排序输入下重叠相同（1–7 与 S02、S03 各重叠 5 秒）取开始时间最早的发言 S03（0–6），而不是列表在先但较晚开始的 S02。
	if got := TurnSpeaker(turns, 1, 7); got != "S03" {
		t.Fatalf("重叠平局应取最早发言 S03，得到 %q", got)
	}
	// 最大重叠胜出：1–9 与 S02 重叠 6 秒，与 S03 重叠 5 秒。
	if got := TurnSpeaker(turns, 1, 9); got != "S02" {
		t.Fatalf("最大重叠应为 S02，得到 %q", got)
	}
	// 最大重叠胜出：1–5 与 S03 重叠 4 秒，与 S02 重叠 3 秒。
	if got := TurnSpeaker(turns, 1, 5); got != "S03" {
		t.Fatalf("最大重叠应为 S03，得到 %q", got)
	}
	// 零重叠（只有端点相接）不算重叠，留空。
	if got := TurnSpeaker(turns, 20, 25); got != "" {
		t.Fatalf("无重叠应留空，得到 %q", got)
	}
	// 毫秒取整后相等也按平局处理。
	if got := TurnSpeaker([]TranscriptTurn{{Speaker: "B", Start: 0, End: 1.0004}, {Speaker: "A", Start: 0, End: 1.0004}}, 0, 1.0004); got != "B" {
		t.Fatalf("同起点平局取列表在先者，得到 %q", got)
	}
}

func TestFormatCaptionsEditedSpeakersAndTimeline(t *testing.T) {
	captions := []Caption{
		{Start: 0.125, End: 1.9876, Text: "你好 <&>\n\n第二行", Speaker: "  张  三 & <哥>  "},
		{Start: 2.5, End: 4, Text: "未分配正文"},
		{Start: 4.001, End: 5.9994, Text: "Bob", Speaker: "Bob (A&B)"},
	}
	srt, err := FormatCaptions(captions, "srt", true)
	if err != nil {
		t.Fatal(err)
	}
	wantSRT := "1\n00:00:00,125 --> 00:00:01,988\n张 三 & <哥>: 你好 <&>\n第二行\n\n" +
		"2\n00:00:02,500 --> 00:00:04,000\n未分配正文\n\n" +
		"3\n00:00:04,001 --> 00:00:05,999\nBob (A&B): Bob\n"
	if srt != wantSRT {
		t.Fatalf("SRT 导出不符合预期：\n%q\nwant:\n%q", srt, wantSRT)
	}

	vtt, err := FormatCaptions(captions, "vtt", true)
	if err != nil {
		t.Fatal(err)
	}
	wantVTT := "WEBVTT\n\n00:00:00.125 --> 00:00:01.988\n<v 张 三 &amp; &lt;哥&gt;>你好 &lt;&amp;&gt;\n第二行\n\n" +
		"00:00:02.500 --> 00:00:04.000\n未分配正文\n\n" +
		"00:00:04.001 --> 00:00:05.999\n<v Bob (A&amp;B)>Bob\n"
	if vtt != wantVTT {
		t.Fatalf("VTT 导出不符合预期：\n%q\nwant:\n%q", vtt, wantVTT)
	}

	txt, err := FormatCaptions(captions, "txt", true)
	if err != nil || !strings.Contains(txt, "张 三 & <哥>: 你好") || !strings.Contains(txt, "\n未分配正文\n") || !strings.Contains(txt, "Bob (A&B): Bob") {
		t.Fatalf("TXT 带说话人导出错误：%v %q", err, txt)
	}
	// withSpeaker=false 或空归属时不加名字前缀；无引用的人工说话人不传进 captions 即不会出现。
	plain, err := FormatCaptions(captions, "srt", false)
	if err != nil || strings.Contains(plain, "张 三") || strings.Contains(plain, "Bob (A&B):") {
		t.Fatalf("关闭说话人后不应带名字：%v %q", err, plain)
	}
}
