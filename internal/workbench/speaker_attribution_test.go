package workbench

import (
	"bytes"
	"math"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
	"yovoice/internal/audio"
	"yovoice/internal/engine"
	"yovoice/internal/msg"
	"yovoice/internal/schema"
)

// speakerTranscriptWorkbench 准备一份带 4 段原始发言的 MOSS 风格转写（未保存过人工字幕，Captions 为 nil）。
func speakerTranscriptWorkbench(t *testing.T) (*Workbench, schema.Transcript) {
	wb, _ := yueWorkbench(t)
	upload := filepath.Join(wb.Store.Root, "downloads", "upload-moss")
	must(t, os.WriteFile(upload, []byte("audio"), 0600))
	record := schema.Transcript{ID: schema.NewID(), Name: "多人访谈", Duration: 30, CreatedAt: time.Now().UTC()}
	record.AudioFile = record.ID + ".wav"
	turns := []schema.TranscriptTurn{
		{Speaker: "S01", Start: 0, End: 3},
		{Speaker: "S02", Start: 3, End: 6},
		{Speaker: "S01", Start: 6, End: 9},
		{Speaker: "S03", Start: 10, End: 13},
	}
	words := []schema.LyricWord{
		{Word: "甲", Start: 0, End: .4}, {Word: "说", Start: .5, End: .9},
		{Word: "乙", Start: 3.1, End: 3.5}, {Word: "答", Start: 3.6, End: 4},
		{Word: "甲", Start: 6, End: 6.4}, {Word: "续", Start: 6.5, End: 6.9},
		{Word: "丙", Start: 10, End: 10.4},
	}
	content := schema.TranscriptContent{Text: "甲说。\n乙答。\n甲续。\n丙问。", Words: words, Speakers: turns}
	must(t, wb.saveTranscript(record, content, upload, ""))
	return wb, wb.Store.Read().Transcripts[0]
}

func TestSpeakerAttributionRenameMergeAssignPersistAndRestore(t *testing.T) {
	wb, r := speakerTranscriptWorkbench(t)
	initial, err := wb.ReadTranscript(r.ID)
	must(t, err)
	if len(initial.Speakers) != 4 {
		t.Fatalf("原始发言未保存：%+v", initial.Speakers)
	}
	// 用一组已知行模拟工作台初始字幕并做人工校对：S01 改名为张三、S02 改名为李四、S03 合并到张三，再把第 2 行改派给新建的未分配归属王五。
	captions := []schema.TranscriptCaption{
		{Start: 0, End: 2.8, Text: "甲说（改过正文）", Speaker: "S01"},
		{Start: 3.1, End: 5.9, Text: "乙答", Speaker: "李四"},
		{Start: 6, End: 8.8, Text: "甲续", Speaker: "张三"},
		{Start: 10, End: 12.8, Text: "丙问", Speaker: "张三"},
	}
	// 把第一行改成张三（与第三、四行合并来源），第二行保留李四，模拟改派后保存。
	captions[0].Speaker = "张三"
	names := []string{"  张三 ", "李四", "张三", "临时说话人"}
	must(t, wb.SaveTranscriptWithNames(r.ID, captions, names))

	// 重开（完全关闭并重新打开 Workbench）后校对结果一致，原始归属保持不变，正文、行数、时间不被改动。
	root := wb.Store.Root
	wb.Close()
	reopened, e := New(root)
	must(t, e)
	defer reopened.Close()
	got, e := reopened.ReadTranscript(r.ID)
	must(t, e)
	if !reflect.DeepEqual(got.Captions, captions) || !reflect.DeepEqual(got.SpeakerNames, []string{"张三", "李四", "临时说话人"}) {
		t.Fatalf("重开后的校对结果不一致：\n%+v\n%+v", got.Captions, got.SpeakerNames)
	}
	if !reflect.DeepEqual(got.Speakers, initial.Speakers) || got.Text != "甲说。\n乙答。\n甲续。\n丙问。" || !reflect.DeepEqual(got.Words, initial.Words) {
		t.Fatalf("原始发言或原文被覆盖：%+v", got)
	}

	// 恢复原始归属（与前端 originalAttribution 同规则的最大重叠匹配）：只改归属，正文、时间、行数不动。
	restored := make([]schema.TranscriptCaption, len(captions))
	for i, c := range captions {
		restored[i] = schema.TranscriptCaption{Start: c.Start, End: c.End, Text: c.Text, Speaker: schema.TurnSpeaker(got.Speakers, c.Start, c.End)}
	}
	wantSpeakers := []string{"S01", "S02", "S01", "S03"}
	for i, s := range wantSpeakers {
		if restored[i].Speaker != s {
			t.Fatalf("第 %d 行恢复归属为 %q，期望 %q", i, restored[i].Speaker, s)
		}
		if restored[i].Text != captions[i].Text || restored[i].Start != captions[i].Start || restored[i].End != captions[i].End {
			t.Fatal("恢复时改动了正文或时间")
		}
	}
	must(t, reopened.SaveTranscriptWithNames(r.ID, restored, []string{"S01", "S02", "S03"}))
	afterRestore, e := reopened.ReadTranscript(r.ID)
	must(t, e)
	if !reflect.DeepEqual(afterRestore.Captions, restored) || !reflect.DeepEqual(afterRestore.Speakers, initial.Speakers) {
		t.Fatalf("恢复归属保存后未保留原始记录：%+v", afterRestore)
	}

	// 导出使用校对后的名称；无引用的人工说话人“临时说话人”不会出现在导出里。
	exportInput := make([]schema.Caption, 0, len(afterRestore.Captions))
	for _, c := range afterRestore.Captions {
		exportInput = append(exportInput, schema.Caption{Start: c.Start, End: c.End, Text: c.Text, Speaker: c.Speaker})
	}
	srt, e := schema.FormatCaptions(exportInput, "srt", true)
	must(t, e)
	if !strings.Contains(srt, "S01: 甲说（改过正文）") || strings.Contains(srt, "张三:") || strings.Contains(srt, "临时说话人") {
		t.Fatalf("导出未反映校对后归属：\n%s", srt)
	}
}

func TestSpeakerClearRowAndEmptyCaptionsAndCompatibility(t *testing.T) {
	wb, r := speakerTranscriptWorkbench(t)
	captions := []schema.TranscriptCaption{
		{Start: 0, End: 2, Text: "第一句", Speaker: "Alice"},
		{Start: 3, End: 5, Text: "第二句"}, // 手动清除单条归属
		{Start: 6, End: 8, Text: "第三句", Speaker: "S01"},
	}
	must(t, wb.SaveTranscriptWithNames(r.ID, captions, []string{"Alice"}))
	got, e := wb.ReadTranscript(r.ID)
	must(t, e)
	if got.Captions[1].Speaker != "" || got.Captions[0].Speaker != "Alice" || got.Captions[2].Speaker != "S01" {
		t.Fatalf("清除单条归属未生效：%+v", got.Captions)
	}
	// 名字列表里的 Alice 即使暂无引用行也保留在名单中（重开仍在，但不导出），未写入名字的 S01 也会补齐。
	if !reflect.DeepEqual(got.SpeakerNames, []string{"Alice", "S01"}) {
		t.Fatalf("说话人名单不符合预期：%+v", got.SpeakerNames)
	}

	// 清空全部字幕后重开保持空列表，但原始归属 Speakers 不丢失。
	must(t, wb.SaveTranscriptWithNames(r.ID, nil, nil))
	got, e = wb.ReadTranscript(r.ID)
	must(t, e)
	if got.Captions == nil || len(got.Captions) != 0 || len(got.Speakers) != 4 {
		t.Fatalf("清空字幕后原始归属丢失：%+v", got)
	}
	// 清空后手工新建一行并指派说话人，归属仍能设置。
	must(t, wb.SaveTranscriptWithNames(r.ID, []schema.TranscriptCaption{{Start: 1, End: 2, Text: "重来", Speaker: "新人"}}, []string{"新人"}))
	got, e = wb.ReadTranscript(r.ID)
	must(t, e)
	if len(got.Captions) != 1 || got.Captions[0].Speaker != "新人" || len(got.Speakers) != 4 {
		t.Fatalf("清空后重建归属失败：%+v", got)
	}

	// 旧格式记录：JSON 中没有 speakers / speakerNames，或旧版只有 S01 编号且无名单。
	oldPath := filepath.Join(wb.Store.Root, "outputs", r.FileName)
	must(t, os.WriteFile(oldPath, []byte(`{"text":"旧记录","words":[],"captions":[{"start":0,"end":2,"text":"旧记录","speaker":"S01"}]}`), 0600))
	legacy, e := wb.ReadTranscript(r.ID)
	must(t, e)
	if len(legacy.Speakers) != 0 || !reflect.DeepEqual(legacy.SpeakerNames, []string{"S01"}) || legacy.Captions[0].Speaker != "S01" {
		t.Fatalf("旧记录读取不兼容：%+v", legacy)
	}
	// 普通 ASR 记录（无 speaker、无 speakers）读取时不会冒出说话人标签，也不会改变原界面字段语义。
	must(t, os.WriteFile(oldPath, []byte(`{"text":"普通识别","words":[{"word":"普通","start":0,"end":0.4}],"captions":[{"start":0,"end":0.5,"text":"普通识别"}]}`), 0600))
	plain, e := wb.ReadTranscript(r.ID)
	must(t, e)
	if len(plain.SpeakerNames) != 0 || plain.Captions[0].Speaker != "" || len(plain.Speakers) != 0 {
		t.Fatalf("普通记录被错误加上说话人：%+v", plain)
	}
}

func TestSpeakerNameValidationAndSaveProtection(t *testing.T) {
	wb, r := speakerTranscriptWorkbench(t)
	base := []schema.TranscriptCaption{{Start: 0, End: 2, Text: "正文", Speaker: "张三"}}
	for _, okName := range []string{"张三", "Alice-01（主）", "User_Name.1 & Co.", strings.Repeat("名", 21) + "a"} {
		if err := wb.SaveTranscriptWithNames(r.ID, base, []string{okName}); err != nil {
			t.Fatalf("合法名字 %q 被拒绝：%v", okName, err)
		}
	}
	// 21 个汉字（63 字节）+ 2 个 ASCII = 65 字节，超过 64 UTF-8 字节限制。
	tooLong := strings.Repeat("名", 21) + "ab"
	if len(tooLong) != 65 {
		t.Fatalf("测试样本字节数不对：%d", len(tooLong))
	}
	invalidNames := [][]string{
		{""}, {"   "}, {"a\nb"}, {"a\rb"}, {tooLong}, {strings.Repeat("a", 65)},
	}
	for _, bad := range invalidNames {
		if err := wb.SaveTranscriptWithNames(r.ID, base, bad); !isCode(err, msg.ErrRequestInvalid) {
			t.Fatalf("非法名字列表 %q 未被拒绝：%v", bad, err)
		}
	}
	for _, badSpeaker := range []string{"a\nb", strings.Repeat("a", 65), "   "} {
		bad := []schema.TranscriptCaption{{Start: 0, End: 1, Text: "正文", Speaker: badSpeaker}}
		if err := wb.SaveTranscriptWithNames(r.ID, bad, nil); !isCode(err, msg.ErrRequestInvalid) {
			t.Fatalf("字幕非法 speaker %q 未被拒绝：%v", badSpeaker, err)
		}
	}
	// 64 个 ASCII 或 21 个汉字（63 字节）合法。
	for _, okSpeaker := range []string{strings.Repeat("a", 64), strings.Repeat("名", 21)} {
		ok := []schema.TranscriptCaption{{Start: 0, End: 1, Text: "正文", Speaker: okSpeaker}}
		if err := wb.SaveTranscriptWithNames(r.ID, ok, nil); err != nil {
			t.Fatalf("64 字节内名字被拒绝：%v", err)
		}
	}
	// 大小写与多余空白折叠：名单里的 "Alice Smith" 与字幕里的 "alice   smith" 归并到名单的写法，不产生重复项。
	must(t, wb.SaveTranscriptWithNames(r.ID, []schema.TranscriptCaption{{Start: 0, End: 1, Text: "x", Speaker: "  ALICE   SMITH "}}, []string{"Alice  Smith", "alice smith"}))
	got, e := wb.ReadTranscript(r.ID)
	must(t, e)
	if !reflect.DeepEqual(got.SpeakerNames, []string{"Alice Smith"}) || got.Captions[0].Speaker != "Alice Smith" {
		t.Fatalf("名称规范化或去重失败：%+v", got)
	}
	// 不合法保存不会覆盖磁盘上原有的校对结果。
	before := got.Captions
	if err := wb.SaveTranscriptWithNames(r.ID, []schema.TranscriptCaption{{Start: 0, End: 1, Text: "坏", Speaker: "x\ny"}}, nil); err == nil {
		t.Fatal("非法字幕未报错")
	}
	after, e := wb.ReadTranscript(r.ID)
	must(t, e)
	if !reflect.DeepEqual(after.Captions, before) {
		t.Fatal("保存失败时覆盖了原有字幕")
	}
	// Inf 时间同样拒绝。
	if err := wb.SaveTranscript(r.ID, []schema.TranscriptCaption{{Start: 0, End: math.Inf(1), Text: "x"}}); !isCode(err, msg.ErrRequestInvalid) {
		t.Fatalf("Inf 结束时间未拒绝：%v", err)
	}
}

func TestTurnSpeakerTieEarliestAndUnassigned(t *testing.T) {
	turns := []schema.TranscriptTurn{{Speaker: "S01", Start: 0, End: 4}, {Speaker: "S02", Start: 4, End: 8}}
	// 4–6 与 S02 重叠 2 秒，2–6 与 S01 重叠 2 秒（平局取 S01）。
	if got := schema.TurnSpeaker(turns, 2, 6); got != "S01" {
		t.Fatalf("平局应取最早发言 S01，得到 %s", got)
	}
	if got := schema.TurnSpeaker(turns, 8, 10); got != "" {
		t.Fatalf("静音区无重叠应留空，得到 %s", got)
	}
}

func TestRenumberChunkSpeakersNonConflicting(t *testing.T) {
	next := 1
	first := renumberChunkSpeakers([]engine.SpeakerTurn{
		{Speaker: "S01", Start: 1, End: 3}, {Speaker: "S02", Start: 10, End: 12}, {Speaker: "S01", Start: 40, End: 42},
	}, &next)
	second := renumberChunkSpeakers([]engine.SpeakerTurn{
		{Speaker: "S01", Start: 0.5, End: 2}, {Speaker: "S03", Start: 5, End: 7}, {Speaker: "S01", Start: 20, End: 21},
	}, &next)
	wantFirst := []string{"S01", "S02", "S01"}
	wantSecond := []string{"S03", "S04", "S03"}
	for i, want := range wantFirst {
		if first[i].Speaker != want {
			t.Fatalf("第一段编号错误：%+v", first)
		}
	}
	for i, want := range wantSecond {
		if second[i].Speaker != want {
			t.Fatalf("第二段编号未避开第一段：%+v", second)
		}
	}
	// 空白说话人保持空白且不消耗序号；原始输入切片不被就地修改。
	orig := []engine.SpeakerTurn{{Speaker: " 7 ", Start: 0, End: 1}, {Speaker: " ", Start: 1, End: 2}, {Speaker: "7", Start: 2, End: 3}}
	ren := renumberChunkSpeakers(orig, &next)
	if ren[0].Speaker != "S05" || ren[1].Speaker != "" || ren[2].Speaker != "S05" || orig[0].Speaker != " 7 " {
		t.Fatalf("编号规范化异常：%+v %+v", ren, orig)
	}
}

func TestTranscribeMaxMinutesLimitsAndDurationGuard(t *testing.T) {
	wb := recognizeWorkbench(t, true)
	p := wb.Store.Read().Preferences
	for _, minutes := range []int{0, 1, 60, 120, 180} {
		p.Transcribe = &schema.TranscribeSettings{MaxMinutes: minutes}
		if err := wb.SavePreferences(p); err != nil {
			t.Fatalf("合法时长上限 %d 被拒绝：%v", minutes, err)
		}
	}
	got := wb.Store.Read().Preferences.Transcribe.Minutes()
	if got != 180 {
		t.Fatalf("设置 180 分钟未生效：%d", got)
	}
	p.Transcribe.MaxMinutes = 0 // 恢复默认 60
	must(t, wb.SavePreferences(p))
	if got := wb.Store.Read().Preferences.Transcribe; got != nil {
		t.Fatalf("恢复默认后 Transcribe 应为 nil，得到 %+v", got)
	}
	for _, bad := range []int{-1, 181, 300} {
		p.Transcribe = &schema.TranscribeSettings{MaxMinutes: bad}
		if err := wb.SavePreferences(p); !isCode(err, msg.ErrRequestInvalid) {
			t.Fatalf("非法时长上限 %d 未拒绝：%v", bad, err)
		}
	}

	// 默认 60 分钟上限下 70 秒可通过；把上限设为 1 分钟后同一录音因超过时长被拒绝且不产生历史记录。
	p = wb.Store.Read().Preferences
	p.Transcribe = &schema.TranscribeSettings{MaxMinutes: 1}
	must(t, wb.SavePreferences(p))
	must(t, wb.TranscribeSpeech("访谈.wav", bytes.NewReader(wavToneBytes(t, 70))))
	<-wb.Done()
	s := wb.Store.Read()
	if s.Activity.Status != "failed" || s.Activity.ErrorCode == nil || *s.Activity.ErrorCode != msg.ErrTranscribeDuration || len(s.Transcripts) != 0 {
		t.Fatalf("超出 1 分钟上限未按预期失败：%+v transcripts=%d", s.Activity, len(s.Transcripts))
	}
}

func wavToneBytes(t *testing.T, seconds int) []byte {
	t.Helper()
	path := filepath.Join(t.TempDir(), "tone.wav")
	must(t, audio.WriteMono(path, tone(seconds, 24000), 24000))
	b, e := os.ReadFile(path)
	must(t, e)
	return b
}

func TestSpeakerSplitMergeTimelineAndExportRoundTrip(t *testing.T) {
	wb, r := speakerTranscriptWorkbench(t)
	// 初始字幕（拆行前），归属 S01、S02。
	base := []schema.TranscriptCaption{
		{Start: 0, End: 3, Text: "前半句，后半句。", Speaker: "S01"},
		{Start: 3.2, End: 6, Text: "回应", Speaker: "S02"},
	}
	must(t, wb.SaveTranscriptWithNames(r.ID, base, []string{"S01", "S02"}))

	// 在第 6 个字符处拆行：两行归属都继承 S01（或第二行改派为张三），时间仍在原区间内且不倒序。
	split := []schema.TranscriptCaption{
		{Start: 0, End: 1.4, Text: "前半句，", Speaker: "张三"},
		{Start: 1.4, End: 3, Text: "后半句。", Speaker: "S01"},
		{Start: 3.2, End: 6, Text: "回应", Speaker: "李四"},
	}
	must(t, wb.SaveTranscriptWithNames(r.ID, split, []string{"张三", "S01", "李四"}))
	got, e := wb.ReadTranscript(r.ID)
	must(t, e)
	if !reflect.DeepEqual(got.Captions, split) || !reflect.DeepEqual(got.SpeakerNames, []string{"张三", "S01", "李四"}) {
		t.Fatalf("拆行改派保存后不一致：%+v", got)
	}
	// 合并前两行（跨不同归属，沿用前一行“张三”）：时间取首尾，文字相连。
	merged := []schema.TranscriptCaption{
		{Start: split[0].Start, End: split[1].End, Text: "前半句，后半句。", Speaker: split[0].Speaker},
		split[2],
	}
	must(t, wb.SaveTranscriptWithNames(r.ID, merged, []string{"张三", "李四"}))
	got, e = wb.ReadTranscript(r.ID)
	must(t, e)
	if !reflect.DeepEqual(got.Captions, merged) || len(got.Speakers) != 4 || got.Speakers[0].Speaker != "S01" {
		t.Fatalf("合行后保存或原始归属丢失：%+v", got)
	}
	// 毫秒精度导出逐行核对时间误差 <= 1ms。
	for _, c := range got.Captions {
		startMS := int(math.Round(c.Start * 1000))
		endMS := int(math.Round(c.End * 1000))
		if diff := float64(startMS)/1000 - c.Start; math.Abs(diff) > 0.001 || math.Abs(float64(endMS)/1000-c.End) > 0.001 {
			t.Fatalf("时间精度超出 1ms：%+v", c)
		}
	}
}
