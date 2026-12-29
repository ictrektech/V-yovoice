# Changelog

各版本的重要更新记录。日常改动记入 `Unreleased`；发布前合并重复项，整理为简短的功能、改进和修复说明。

## [Unreleased]

### English

- VOS now lists speech and creative models together under Models and Nodes, with category filters and search. Settings no longer duplicates the list.
- VOS model management now shows Qwen3 Forced Aligner as a reusable auxiliary model. ASR models list it as a dependency, duplicate ASR rows are merged, and a missing dependency is shown separately from the installed main model.

- With reduced motion enabled, progress bars and loading icons no longer flicker during transcription, model downloads, or other background tasks.
- Real-time Dialogue: the orb now stays still when idle and only moves during an active call; reduced-motion mode no longer makes the orb or status indicators flicker.
- VOS Model Management and API Documentation: embedded pages now keep the normal root font scale and a wider content column, so card metadata, endpoint tables, and method badges are easier to read.
- YuE2 with a composition LoRA: the score is written and checked before singing. If the LoRA made YuE2 write a broken score (no key or meter), generation stops before spending minutes singing it and asks you to lower the LoRA strength. A good score is sung as before.
- Lyric meter: lines much longer than the other lines of the same section are listed under the lyrics with their syllable count, because they tend to sound rushed. Click one to select it.
- YuE2: the style field warns when the style piles up `no …` / `without …` / `avoid …` words, which don't keep instruments out and can make the singing sound choked. Ocho and the yovoice skill now name the instruments that play instead.
- Fixed the macOS app freezing with the window stuck and one CPU core at 100% (often right after switching pages) on macOS 26.0 and 26.1. That WebKit version loops forever working out styles when a page holding tooltips or menus is hidden; the app now avoids the pattern that triggers it (#275).
- Desktop YuE2 style packs: download *YuE2 Instrumental* (songs with no vocals), *YuE2 Real Audio* (a sound closer to a real recording) or *Ethio-Music-YuE2* (Ethiopian styles) under Settings › Models › LoRA, then click Use in Music › Advanced › LoRA to load them with the recommended strength. The packs are community-made and licensed CC BY-NC 4.0, so music made with them is for non-commercial use only.
- Importing a YuE2 LoRA detects whether it is for the composition or timbre stage and lists it there. Files it cannot map are rejected with the reason instead of failing at generation. Imported LoRAs can be deleted.
- Downloading style packs, importing and deleting LoRAs moved to a new LoRA tab under Settings › Models. The music inspector keeps only the composition and timbre LoRA pickers and their strengths; *Manage* opens the tab. Downloaded packs are listed in the pickers, and picking one applies its recommended strength and trigger word (and its other stage, if that stage has no LoRA yet).
- Style packs share the download queue with models: while another model or pack is downloading, a pack you download shows Queued and starts once the ones ahead finish. You can also cancel it while it waits.
- Melody score: move the vocal up or down an octave, or transpose the whole score by a semitone (notes, chords and key together). YuE2 sings in the register the vocal is written in, so switching between a male and a female voice needs the octave move; the score warns when the vocal sits outside YuE2's usual range, and Ocho suggests the move when the style's voice and the register disagree.
- Style packs *YuE2 Male Voice* and *YuE2 Female Voice* (composition stage, CC BY-NC 4.0) lean the lead toward one adult man or woman.
- LoRAs that hold both stages in one file, such as those made for ComfyUI's YuE nodes, and ntc-ai's slider files now import: both-stage files are split into a composition and a timbre LoRA with the same name.
- Melody score: pick a new key from a list instead of stepping by semitones. Each key moves up or down, whichever keeps the vocal in YuE2's usual range; transposing now reaches ±24 semitones. *Match chords of repeated sections* gives later choruses and other repeated sections the chords of their first appearance, moved to the section's key when it changed.
- Style packs *YuE2 Instrumental KTO* (composition, keeps instrumentals free of singing) and *GRVL Thunder* (both stages, a raspy female rock and soul voice), both CC BY-NC 4.0. Packs that need a trigger word show it, and *Use* adds it to the start of the style. LoRAs whose factors are named `lora_a` / `lora_b` now import.
- Remote recognition retries a failed first worker process once while preserving the uploaded audio, and keeps worker error output for diagnosis. A transient first worker failure no longer fails the user's first recognition.
- Remote recognition now converts uploads to 16 kHz mono and splits them within the target model's approved duration and byte limits before scheduling each part. Oversized or rejected input shows an actionable message instead of `BACKEND_TRANSFER_CONFLICT`.
- On desktop, *Re-render the timbre* in a YuE2 version's menu renders the same song again with a new seed: the melody, arrangement and phrasing stay exactly as they were and only the sound changes, for a take whose composition you like but whose audio came out muddy or noisy. It works for versions generated from this release on.
- The yovoice skill has YuE2 tips from official docs and community tests: what style tags actually change, why `instrumental` in the style doesn't stop the vocals, matching syllables to notes, and when to use a LoRA.
- On desktop, *Community Music* in the sidebar (below My Voices) lists songs shared to the yovoice community. Click a sleeve to play it on a 3D turntable: drag the tonearm to seek, hold the record to scratch, and drag the background to look around. A readout under the deck shows the groove passing under the stylus, with speed, radius, level and time. Aligned lyrics follow the song word by word, and clicking a line plays from there. Sort by newest or most played, filter by tag or title, like songs, and after signing in under Settings › Community show only your own shares.
- Remote compute nodes configured in V-Scheduler now appear directly across Speech and Transcribe pages with in-place model deployment, clear progress feedback, and auto-dismissing error notices.
- Community Music keeps the songs you've played on this computer, so playing one again, seeking or switching back starts right away without downloading it again. The cache stays under 512 MB, removes the songs not played for the longest first, and counts as Cache under Settings › General › Storage.
- Ocho and the yovoice skill know more music theory for melody scores: chords in each key, common pop progressions (including the 4536251 and canon progressions), colour chords, melody shape, a last-chorus key lift, and how to fit Mandarin tones to the melody so words stay clear. Ocho can also write in the manner of 2000s Mandopop (China-wind pop, piano R&B, soulful R&B, opera-fused hip-hop, soaring ballads, clear-voiced band pop) from those styles' musical traits, without naming or imitating any singer.
- AI requests no longer time out: a long chat with Ocho that takes many steps, or a slow writing or image request, is no longer cut off after 10 minutes. Stop one yourself if it gets stuck.
- When a model or engine download can't reach its source (for example, the site is blocked or points to this computer), the error now names the address and suggests checking the network, proxy or hosts file, instead of showing an unknown error.
- If yovoice was force-quit, or the computer restarted or lost power, the next start no longer reports it as a crash or prompts you to file one. The feedback dialog and the prefilled issue call it an unclean exit; only an exit that left crash output counts as a crash.
- XTTS v2 now speaks Chinese: the text is converted to tone-numbered pinyin first, as the original XTTS does, and numbers are read out in Chinese. Before, it produced only a few drawn-out sounds and stopped. A character with several readings can still be misread inside a word. Japanese and Korean are no longer offered for XTTS, because their speech came out wrong.
- The model picker warns when the chosen model is close to or larger than your GPU's memory, with the model size and the memory the engine reported. A model that doesn't fit can make a take run for hours and then fail. New music works default to ACE-Step 1.5 Turbo Q8 (6.19 GB) instead of BF16 (10.09 GB), which is too big for a 10 GB card. GPU memory is read when the engine starts on CUDA.
- History shows the reference voice each take used, and exporting a take adds the voice name to the default file name.
- New speech model Fish Audio S2 Pro (Q8 6.32 GB / BF16 10.23 GB): default voice and voice cloning in 80+ languages, 44.1 kHz output. Write directions such as [whispering] or [laughing] in square brackets in the text; long text is never split inside a bracket. Cloning requires the reference transcript. 12 GB+ VRAM is recommended, and the weights are for research and non-commercial use only. Built with Fish Audio.
- New music model MiniMax-Music3 (Q4 8.45 GB / Q8 13.54 GB): sung songs from a style description and lyrics, 10–300 seconds. It needs lyrics and has no instrumental mode. Its community licence asks that published songs be labelled as AI-generated.
- New sound effect model MOSS-SoundEffect v2 (Q8 4.00 GB / BF16 6.63 GB): sound effects from a Chinese or English description, up to 30 seconds.
- YuE2 gains the *Guidance scale* and *Lyrics guidance scale* options under Music › Advanced; lyrics guidance scale appears once the engine supports it.
- ACE Music V1 Flash and YuE2 RS-FTW 4.6B are prepared and will appear in Settings › Models after the next engine update.
- Settings › General › Features can now hide *Community music* on its own. Sharing your songs to the community still works. Hiding *Music generation* hides Community music too.
- Songs YuE2 sang from a melody score now get word-by-word lyric timing on the playback page without the Lyric Aligner. Each line is matched to its notes in the score (YuE2 sings one syllable per note), its start is taken from the vocals heard in the song or from your line sync, and the words inside follow the notes' rhythm, keeping held notes, syncopation and rests. Auto-align still takes priority when you run it.
- Songs with lyrics must now be shared with aligned lyrics: the *Share without lyrics* option is gone, and a song whose lyrics aren't aligned (with Auto-align, line sync or word editing) can't be shared until they are. Instrumentals are shared as before.
- Community Music now stays in sync with the server: coming back to the page or to the window fetches the latest songs, likes and play counts without interrupting what's playing. Before, the list only changed when you changed the sort or filters.
- *Transcribe to MIDI* now asks a few things first: which MuScriptor model to use (new optional *Medium*, 1.2 GB, and *Large*, 5.5 GB, are more accurate and slower; the largest installed is the default), whether to transcribe only the instrument groups you can hear so it doesn't invent parts, and whether to snap notes to the beat. Your choices are remembered.
- Transcribed MIDI now follows the song's beat: the tempo, meter and key are found from the notes, bar 1 starts with the song, and a song that speeds up or slows down gets a tempo change per bar instead of drifting off the bar lines. Before, every transcription came out at one fixed tempo in 4/4.
- A *Beats and bars* panel on transcribed score projects fixes a wrong guess: halve or double the tempo, type it, pick the meter, move the bar line a beat earlier or later, or change the snapping. Each change re-reads the original transcription, and Undo goes back one step.
- Beats and bars now follow MuScriptor's options. When the playing speeds up and slows down, choose *Follow the playing* (a tempo change per bar) or *One tempo* (the whole song at one tempo, for a song that should be steady). A *Tidy notes* row snaps to the grid (the new default *Auto* picks the grid the notes already lean toward, from quarter notes to thirty-second notes and triplets), sets how far notes move toward it, closes short rests, and drops the empty bars before the first note. When bars are dropped, the stem preview skips the same stretch of the original so it still lines up. The CLI gets `--quantize auto`, `--quantize-strength`, `--fill-gaps`, `--trim-leading-bars`, `--fixed-tempo` and `--meter`.
- Score projects can be exported as sheet music: *Export › Sheet music PDF (MuseScore)* in the desktop app, or `yovoice score sheets`, engraves the score with MuseScore 4 into a folder with a full score, a PDF per part, tablature for guitar and bass, MusicXML and MIDI. MuseScore 4 is not bundled; install it from musescore.org.
- The stem studio for a transcription has a muted *Metronome* track: unmute it to hear whether the bars line up with the original.
- `yovoice to-midi` gains `--model`, `--instruments`, `--quantize` and `--bpm`, and its output follows the detected beat too.
- Settings › AI services adds Rapid-MLX, a local server for Apple silicon Macs, next to Ollama and LM Studio. It defaults to `http://127.0.0.1:8000/v1`, needs no key and syncs its model list.
- New optional speech recognizer *MOSS-Transcribe-Diarize* (Settings › Models › Speech recognition, 2.26 GB): transcribes 50+ languages and tells speakers apart. The whole recording is recognized in one pass, so the labels (S01, S02, …) stay consistent; each subtitle line in the transcript editor shows its speaker, and SRT / WebVTT export, copy and `yovoice transcribe` include it. Lines start a new subtitle where the speaker changes (#284).

### 简体中文

- VOS「模型与节点」统一管理语音和创作模型，支持分类筛选和搜索，设置页不再重复展示模型列表。
- VOS 模型管理把 Qwen3 Forced Aligner 作为可复用的辅助模型单独管理；语音识别模型会列出依赖，重复的 ASR 行会合并，缺少依赖时与已安装的主模型分开提示。
- 修复启用“减少动态效果”后，语音转写、模型下载等任务的进度条和加载图标持续闪烁的问题。
- 实时对话：圆球在空闲时保持静止，仅在通话进行中随语音变化；启用“减少动态效果”后，圆球和状态指示不再闪烁。
- VOS 工作台的模型管理与 API 文档内嵌页现在保持正常根字号并放宽内容列，卡片信息、接口表格和方法徽章更易阅读。
- 新增可选语音识别模型 *MOSS-Transcribe-Diarize*（设置 › 模型 › 语音识别，2.26 GB）：50 多种语言，能区分说话人。整段录音一次识别，说话人编号（S01、S02……）前后一致；转写编辑页每行字幕标出说话人，导出 SRT / WebVTT、复制文字和 `yovoice transcribe` 都会带上。说话人切换处另起一行字幕（#284）。

- YuE2 用作曲 LoRA 时，先写谱并检查再演唱。LoRA 让 YuE2 写出坏掉的谱（缺调号或拍号）时，在演唱前停下，不再花几分钟把乱谱唱出来，并提示调低 LoRA 强度；谱面正常时和以前一样。
- 歌词节拍尺：比同段其他行长出一截的行会列在歌词下方并显示音节数，这样的行唱起来容易赶。点一下选中那一行。
- YuE2：风格里堆了 `no …`、`without …`、`avoid …` 这类否定词时，风格栏会提示：这些词挡不住乐器，还可能让演唱发闷。Ocho 和 yovoice 技能改为直接写出要哪些乐器。
- 修复 macOS 26.0、26.1 上应用卡死、窗口不响应、一个 CPU 核满载的问题（常在切换页面后出现）。这个版本的 WebKit 在隐藏含提示或菜单的页面时，样式计算会陷入死循环；应用现在避开了触发它的写法（#275）。
- 桌面端 YuE2 风格包：在“设置 › 模型 › LoRA”下载 *YuE2 Instrumental*（无人声的纯音乐）、*YuE2 Real Audio*（更像真实录音）或 *Ethio-Music-YuE2*（埃塞俄比亚风格），再在“音乐 › 高级设置 › LoRA”点“使用”按推荐强度挂上。风格包由社区制作，许可为 CC BY-NC 4.0，做出的音乐只能非商业使用。
- 导入 YuE2 LoRA 时会识别它属于作曲还是音色阶段，放进对应列表；无法对应的文件会直接说明原因拒绝，不再到生成时才失败。导入的 LoRA 可以删除。
- 下载风格包、导入和删除 LoRA 移到“设置 › 模型”新增的 LoRA 标签页。音乐检查器里只留作曲和音色两个 LoRA 下拉框和强度，点“管理”打开这个标签页。已下载的风格包直接在下拉框里选，选中时套用包的推荐强度和触发词（包里另一个阶段还没选时一起选上）。
- 风格包和模型共用一个下载队列：别的模型或风格包在下载时，点下载的风格包会显示“排队中”，等前面的下完自动开始，也可以取消排队。
- 旋律谱：人声可以升降一个八度，整首可以升降半音（音、和弦、调一起移）。YuE2 按人声线所在的音区唱，换男女声要移八度；人声超出 YuE2 常用音区时旋律谱会提示，风格里的人声和音区对不上时 Ocho 会建议移八度。
- 新增风格包 *YuE2 Male Voice*、*YuE2 Female Voice*（作曲阶段，CC BY-NC 4.0），让主唱偏向一位成年男声或女声。
- 两个阶段装在一个文件里的 LoRA（如为 ComfyUI 的 YuE 节点做的）和 ntc-ai 的滑杆文件现在可以导入：双阶段文件会拆成同名的作曲、音色两个 LoRA。
- 旋律谱：换调改成从列表里选调，不用再一个半音一个半音地点。每个调往上还是往下移，取让人声留在 YuE2 常用音区的方向；移调范围扩到 ±24 半音。新增“统一重复段落的和弦”：后面的副歌等重复段落改用第一次出现时的和弦，段落换了调时按调移过去。
- 新增风格包 *YuE2 Instrumental KTO*（作曲阶段，让纯音乐不出人声）和 *GRVL Thunder*（两个阶段，沙哑有力的女声摇滚与灵魂乐），都是 CC BY-NC 4.0。需要触发词的包会显示触发词，点“使用”时补到风格开头。因子名写成 `lora_a` / `lora_b` 的 LoRA 现在可以导入。
- 远端识别在首次 worker 进程意外失败时会保留已上传音频并自动重试一次，同时保留 worker 错误日志用于排查；偶发的首个 worker 失败不再导致用户第一次识别直接失败。
- 远端识别现在会先在主节点转成 16 kHz 单声道，并按目标模型批准的单段时长和字节限制分段后逐段调度；超出限制或目标节点拒收时会显示可操作的中文提示，不再只显示 `BACKEND_TRANSFER_CONFLICT`。
- 桌面端 YuE2 版本菜单里新增“换个音色重新渲染”：用新的种子把同一首歌再渲染一遍，旋律、编曲和唱法完全不变，只换声音。适合作曲满意、但声音发糊或有杂音的版本。从这个版本起生成的歌曲可以使用。
- yovoice skill 补充了来自官方文档和社区对照测试的 YuE2 经验：哪些风格词真正起作用、为什么风格里写 `instrumental` 挡不住人声、字数与音符对齐、什么时候该用 LoRA。
- 桌面端侧栏“我的声音”下面新增“社区音乐”，列出分享到 yovoice 社区的歌。点封套在 3D 唱机上播放：拖唱臂跳到别处，按住唱片可以搓碟，拖空白处转视角。唱机下面的读数显示唱针下正经过的纹路，以及转速、半径、电平和时间。对齐过的歌词逐字跟着走，点一句从那里放。可以按新到或热门排序，按标签和歌名筛选，喜欢一首歌；在“设置 › 社区”登录后可以只看自己的分享。
- V-Scheduler 中已配置的运行中远端算力节点现在会在「语音生成」与「语音转写」页面直接显示，支持管理员原地一键部署模型、清晰展示部署等待进度，并支持全局错误提示自动消失。
- 社区音乐会把放过的歌存在本机：再放、拖动或切回来都能马上放，不用重新下载。缓存最多占 512 MB，超出时先删最久没放的，算在“设置 › 常规 › 存储”的“缓存”里。
- Ocho 和 yovoice skill 写旋律谱时懂更多乐理：各调的和弦、常用流行进行（含 4536251、卡农进行）、离调与借用和弦、旋律走向、最后一遍副歌升调，以及怎样让旋律顺着普通话声调走、不倒字。也能按 2000 年代华语流行的做法写歌（中国风、钢琴 R&B、灵魂 R&B、融合京剧的嘻哈、高音域抒情、清亮乐队流行），只借音乐手法，不写歌手名、不模仿嗓音。
- AI 请求不再设超时：和 Ocho 对话时步骤多的长任务、较慢的写作或生成图片请求，不会再到 10 分钟就被打断。卡住时可以手动停止。
- 下载模型或引擎时连不上下载源（比如网站被屏蔽，或被指到了本机），现在会说清连不上哪个地址，并提示检查网络、代理或 hosts，不再显示未知错误。
- yovoice 被强制结束、电脑重启或断电后，下次启动不再当作崩溃提示反馈。反馈窗口和预填的 issue 会写成“没有正常退出”，只有留下崩溃输出的才算崩溃。
- XTTS v2 能念中文了：正文先按原版 XTTS 的做法转成带声调的拼音，数字读成中文。之前只会念出几个拖长的音就停下。多音字在词里仍可能读错。XTTS 不再提供日语和韩语，这两种语言念出来不对。
- 选模型时，如果所选模型接近或超过显卡显存，模型下方会提示，并给出模型大小和推理内核报告的显存。装不下的模型可能一首歌跑好几个小时，最后还失败。新建音乐作品的默认模型从 ACE-Step 1.5 Turbo BF16（10.09 GB）改为 Q8（6.19 GB），BF16 对 10 GB 显卡太大。显存在 CUDA 推理内核启动时读取。
- 历史记录显示每一版用的参考音色，导出时默认文件名会带上音色名。
- 新增语音模型 Fish Audio S2 Pro（Q8 6.32 GB / BF16 10.23 GB）：80 多种语言的默认音色与音色克隆，44.1 kHz 输出。正文里可用方括号写语气，如 [whispering]、[laughing]，长文分段不会切开方括号。克隆需填写参考原文。建议 12 GB 以上显存，权重仅限研究与非商业用途。Built with Fish Audio。
- 新增音乐模型 MiniMax-Music3（Q4 8.45 GB / Q8 13.54 GB）：按风格描述和歌词生成演唱歌曲，时长 10–300 秒。必须填歌词，不能生成纯音乐。它的社区许可要求公开发布的歌曲注明由 AI 生成。
- 新增音效模型 MOSS-SoundEffect v2（Q8 4.00 GB / BF16 6.63 GB）：用中文或英文描述生成音效，最长 30 秒。
- YuE2 在“音乐 › 高级”里新增*引导强度*和*歌词引导强度*；歌词引导强度要等引擎支持后才显示。
- ACE Music V1 Flash 和 YuE2 RS-FTW 4.6B 已准备好，下一次引擎更新后会出现在“设置 › 模型”。
- 现在可以在“设置 › 常规 › 功能显示”里单独隐藏“社区音乐”。隐藏后仍可把歌曲分享到社区。隐藏音乐生成时，社区音乐也一并隐藏。
- YuE2 按旋律谱唱的歌，不装歌词对齐模型也有逐字歌词时间。每句歌词先对到谱上的音符（YuE2 一个音唱一个音节），句子从哪里开始以歌里听到的人声或你的逐行校准为准，句内的字按音符节奏走，长音、切分和休止都保留。用过一键对齐时仍以对齐结果为准。
- 有歌词的歌现在必须带着对齐过的歌词分享到社区：去掉了“不带歌词分享”，歌词没对齐（一键对齐、逐行校准或逐字编辑都算）时不能分享。纯音乐照常分享。
- 社区音乐会和服务端同步了：切回这一页或窗口回到前台时会取一次最新的歌、喜欢和播放次数，不打断正在放的歌。以前只有换排序或筛选时列表才会变。
- “转为 MIDI”开始前会先问几件事：用哪个 MuScriptor 模型（新增可选的 *Medium* 1.2 GB 和 *Large* 5.5 GB，更准也更慢；默认用装了的最大那个）、是否只转听得到的几组乐器（避免凭空多出声部）、是否把音对齐节拍。这些选择会记住。
- 转出的 MIDI 现在跟着歌曲的节拍走：速度、拍号和调性从音符里找出，第一小节从歌曲开头算起，忽快忽慢的歌每小节带自己的速度，不再越走越偏离小节线。以前一律按固定速度、4/4 拍排。
- 转写来的编曲作品多了“节拍与小节”面板，用来纠正判错的地方：速度减半或加倍、直接输入速度、选拍号、把小节线提前或推后一拍、改对齐方式。每次调整都重新读取原始转写，撤销可以退回一步。
- 节拍整理对齐 MuScriptor 的选项。演奏忽快忽慢时，可以选“跟着演奏”（每小节一个速度）或“一个速度”（整首按一个速度排，适合本该稳定的歌）。新增“整理音符”一行：对齐网格（新的默认“自动”会挑音符本来最贴近的网格，从四分到三十二分音符和三连音）、对齐力度、补齐短休止、去掉开头空小节。去掉空小节后，分轨试听里的原曲也跳过同一段，仍然对得上。命令行新增 `--quantize auto`、`--quantize-strength`、`--fill-gaps`、`--trim-leading-bars`、`--fixed-tempo` 和 `--meter`。
- 编曲作品可以导出乐谱：桌面端“导出 › 乐谱 PDF（MuseScore）”或 `yovoice score sheets` 用 MuseScore 4 排版到一个文件夹，含总谱、各声部 PDF、吉他和贝斯的六线谱、MusicXML 和 MIDI。MuseScore 4 不随 yovoice 附带，需从 musescore.org 安装。
- 转写结果的分轨工作台多了一条默认静音的“节拍器”轨，打开就能听出小节和原曲对不对得上。
- `yovoice to-midi` 新增 `--model`、`--instruments`、`--quantize` 和 `--bpm`，输出同样按检测到的节拍排小节。
- “设置 › AI 服务”新增 Rapid-MLX（Apple 芯片 Mac 上的本地服务），与 Ollama、LM Studio 并列。默认地址 `http://127.0.0.1:8000/v1`，无需密钥，可同步模型列表。

## [0.0.56] - 2026-12-29

### English

- VOS transcription: add MOSS-Transcribe-Diarize Q8 with Qwen3 Forced Aligner Q8 word alignment for speaker-labeled transcription across both `/v1/audio/transcriptions` and `/v1/audio/transcriptions/full` (verbose JSON and SRT/WebVTT subtitles). Rename or merge speakers, correct individual lines, or restore original speaker labels in the workbench; exports and copy use the edited names.
- VOS admission: resolve bare `moss-transcribe-diarize-q8` model keys to the approved synchronous `audiocpp-moss-transcribe-diarize-q8` permit key instead of rejecting with HTTP 403.
- VOS Model Management: pausing an update clears the cancelled download task instead of leaving "Download incomplete" behind; failed downloads show a compact, dismissible notice; *Unload runtime* shows a loading state and completion message for creative models such as Qwen3-TTS.
- Update the required V-Scheduler dependency lock to `0.1.51`.

### 简体中文

- VOS 转写新增 MOSS-Transcribe-Diarize Q8（配合 Qwen3 Forced Aligner Q8 词级对齐），普通和全文件转写接口的详细 JSON 与 SRT/WebVTT 字幕均带说话人标注；工作台支持说话人改名、合并、逐行纠错和恢复原始编号，复制与导出使用校对后的名称。
- VOS 准入修复：裸模型键 `moss-transcribe-diarize-q8` 优先映射到已批准的同步准入键 `audiocpp-moss-transcribe-diarize-q8`，不再误报 HTTP 403。
- VOS 模型管理：暂停更新后清除已取消的下载任务，失败下载改为紧凑可关闭提示；点击“卸载运行时”时为 Qwen3-TTS 等创作模型显示加载状态和完成提示。
- 更新 V-Scheduler 依赖锁至 `0.1.51`。

## [0.0.55] - 2026-12-18

### English

- Switch `qwen3-asr-0.6b` and `qwen3-asr-1.7b` offline ASR inference in VOS to `audio.cpp` (GGUF Q8_0), resolving ONNX dynamic INT8 decoding regressions while reducing memory usage and latency.
- Upgrade bundled `audio.cpp` to `v0.9.8-mr3-acemusic` and add `cohere-transcribe-2.0` (2B Q8_0 GGUF, 14 languages, verbatim transcription) with independent V-Scheduler approval and input calibration; the transcription API contract is unchanged.
- Update the required V-Scheduler dependency to `>=0.1.15`.

### 简体中文

- 将 VOS 中 `qwen3-asr-0.6b` 与 `qwen3-asr-1.7b` 离线语音转写切换至 `audio.cpp`（GGUF Q8_0）后端，消除 ONNX 动态 INT8 解码崩溃并显著降低延迟与显存占用。
- 升级内置 `audio.cpp` 至 `v0.9.8-mr3-acemusic`，新增 `cohere-transcribe-2.0`（2B Q8_0 GGUF，支持 14 种语言与默认逐字转写），采用独立的 V-Scheduler 审批与输入校准，转写 API 契约保持不变。
- 将 V-Scheduler 依赖版本更新至 `>=0.1.15`。

## [0.0.54] - 2026-12-15

### English

- In VOS, select a reviewed transcript or several history entries in Speech transcription to import recordings and captions into HybRAG, with multi-select history, failed-item retry, duplicate detection, and cited-excerpt playback in answers.
- Stream media uploads to remove the 28 MiB proxy limit while preserving the 500 MiB upload limit and hiding raw FFmpeg errors and temporary paths, and improve word-timestamp sentence segmentation across chunk boundaries.
- Remove the VOS Service tools wrapper: promote Realtime dialogue to a top-level sidebar entry alongside Speech and Transcribe on supported profiles, and place API documentation directly next to Model management.
- Fix a possible 404 when opening V-Voice after an offline VOS cold boot with the required images already installed.
- Surface V-Scheduler 429 admission reason codes (such as `WAIT_MEMORY_HEADROOM`) in busy responses, and update the required V-Scheduler dependency to `>=0.0.209`.

### 简体中文

- 在 VOS「语音转写」中支持将校对稿与录音一键导入 HybRAG，提供历史记录多选、失败重试、重复导入提示与确认更新，并支持在问答引用中点击时间范围回听片段。
- 支持流式媒体上传，解除 28 MiB 代理限制并保留 500 MiB 上限，隐藏 FFmpeg 原始报错与临时路径；优化逐字时间戳句级切分与跨分片边界处理。
- 移除 VOS「服务工具」聚合入口：在支持的设备上将「实时对话」上提为与语音生成、语音转写并列的主侧栏入口，「API 文档」直接与「模型与节点」并列展示；原有服务 API 和独立服务控制台保持不变。
- 修复本地镜像齐全时，VOS 断网冷启动后打开 V-Voice 可能出现 404 的问题。
- 透传 V-Scheduler 准入 429 原因码（如 `WAIT_MEMORY_HEADROOM`），并将 V-Scheduler 依赖版本更新至 `>=0.0.209`。

## [0.0.53] - 2026-12-11

### English

- Redesign Realtime dialogue with an editorial minimalist stage: an audio-reactive organic gradient orb with persona-matched palettes, an anchored circular call/hangup control with local microphone mute, live elapsed timer, and a bottom control dock for persona, language, and Voice / Transcript view switching.
- Consolidate TTS, Speaker recognition, Hotword management, Realtime dialogue, and API documentation under a unified Service tools entry, aligning sidebar navigation and native transcription workflows.
- Surface configured V-Scheduler remote compute nodes directly in Speech and Transcribe pages with in-place model deployment, unified progress indicators, and clearer node/model management.
- Improve remote transcription reliability with automatic retry on transient first-worker failures and 16 kHz mono transcoding/splitting within target model limits.
- Update the required V-Scheduler dependency to `>=0.0.193`.

### 简体中文

- 重新设计「实时对话」界面：新增随语音能量实时响应的氛围渐变球体（按角色匹配柔和色板）、球体下缘圆形通话/挂断控制与本地麦克风静音开关、通话计时，以及底部悬浮控制栏（角色选择、`语音 / 字幕` 视图切换、中英文切换）。
- 将语音合成 TTS、声纹识别、热词管理、实时对话与 API 文档收拢至「服务工具」统一入口，优化侧栏导航与原生语音转写体验。
- 在「语音生成」与「语音转写」页面直接展示 V-Scheduler 已配置的远端算力节点，支持原地一键部署模型与统一进度反馈，优化节点部署管理界面。
- 提升远端语音转写稳定性：首个 worker 偶发失败时自动保留音频重试一次，并在主节点自动转码为 16 kHz 单声道及按模型限制分段调度。
- 将 V-Scheduler 依赖版本更新至 `>=0.0.193`。

## [0.0.52] - 2026-12-09

### English

- Reuse model verification results after VOS restarts to avoid rereading unchanged weights.
- Reduce memory use in HTTP and WebSocket transcription, with configurable per-session input limits. On Jetson Orin, streaming recognition releases native runtime memory when the session ends.
- Simplify model deployment to remote nodes. Apply the workbench theme before showing embedded speech and API pages, and place the execution-node selector above the speaker forms.
- Restore SenseVoice CUDA transcription on Jetson Thor and generic ARM64 CUDA 13 devices. Keep the separate DGX Spark runtime.

### 简体中文

- VOS 重启后复用模型校验结果，避免重复读取未变更的权重。
- 降低 HTTP 和 WebSocket 流式转写的内存占用，并支持配置单次会话的输入上限。Jetson Orin 在流式识别结束后释放原生推理内存。
- 简化远端节点模型部署。内嵌语音页面和 API 页面在显示前应用工作台主题，声纹表单上方统一显示执行节点。
- 恢复 Jetson Thor 和通用 ARM64 CUDA 13 设备上的 SenseVoice CUDA 转写，保留独立的 DGX Spark 运行库。

## [0.0.51] - 2026-12-04

### English

- Register verified NFS models automatically, download weights in the selected node's Model Hub, and reconcile model availability after weight-policy changes.
- Localize the node weight controls and statuses in all supported languages.

### 简体中文

- 自动登记 NFS 上已校验的模型，支持在所选节点的 Model Hub 下载权重，并随节点设置更新可用模型。
- 补齐所有界面语言的节点权重操作与状态文案。

## [0.0.50] - 2026-12-04

### English

- Register verified NFS models automatically, download weights in the selected node's Model Hub, and reconcile model availability after weight-policy changes.

### 简体中文

- 自动登记 NFS 上已校验的模型，支持在所选节点的 Model Hub 下载权重，并随节点设置更新可用模型。

## [0.0.49] - 2026-12-02

### English

- Prepare remote voice models directly from a read-only NFS mount or target Model Hub when available.

### 简体中文

- 分节点可从只读 NFS 或目标节点 Model Hub 直接准备语音模型权重。

## [0.0.48] - 2026-12-01

### English

- The V-yovoice DSH plugin adds a microphone beside the model selector for voice dictation into the unsent chat draft. Recording stops manually or at the configured limit, recognition stays separate from message submission, and text is inserted only while the captured draft is still current; changed drafts keep the transcript for explicit insertion. Audio is transient and is not saved as a conversation attachment.
- Speech generation adds Audio8 TTS Realistic with default voices and voice cloning in 11 languages. Ming 3.0 TTS adds built-in voices, emotion, dialect, speed, pitch, volume and free-form controls. Reference audio can come from a file or generated speech, with auditioning, excerpts and transcripts.
- Generated takes and completed story segments are no longer deleted after a fixed number of versions. Generation history shows the model and saved parameters with JSON export, story narration evens out each line's loudness, and book import recognizes “Name: line” scripts.
- Community sharing can omit unaligned lyrics. Large score exports and stem exports are safer, and the app fixes Linux WebKitGTK freezes, leaked microphones, dropped draft characters, Local API activation after a port change, clipped labels and rapid page-switch errors.
- macOS and Windows check for updates through a small file published with each release instead of the GitHub API, so a shared network that has used up GitHub's hourly limit no longer makes updates fail. On macOS, when GitHub does limit checks, the app says so and when to try again; other update errors show their HTTP status.
- Report a problem: after the app or the inference engine stops unexpectedly, yovoice offers to report it on next launch. Settings › Logs › Report a problem exports a diagnostics package — now with the engine's error output and the system's crash reports — and opens a GitHub issue with your version, system, engine and recent error codes filled in.

### 简体中文

- V-yovoice DSH 插件在模型选择器旁新增语音听写麦克风，可把语音写入未发送的聊天草稿。录音可手动停止或在达到配置时长时自动结束，识别与消息发送完全分离；只有草稿版本未变化时才自动插入，草稿已修改时保留识别文字供明确插入。音频不会被保存为会话附件。
- 语音生成新增 Audio8 TTS Realistic，提供 11 种语言的默认音色和音色克隆。Ming 3.0 TTS 新增内置音色、情感、方言、语速、音高、音量和自由指令控制。参考音频可从文件或生成历史选择，并支持试听、截取和填写原文。
- 生成记录和已完成的故事逐句版本不再按固定版本数删除。生成历史显示模型与保存参数并支持导出 JSON；故事配音逐句统一响度；导入小说可识别“角色：台词”格式。
- 分享歌曲到社区时可省略尚未对齐的歌词。大型乐谱和分轨导出更安全；修复 Linux WebKitGTK 卡死、麦克风未释放、快速输入正文丢字、修改本地接口端口后无法启用、文字截断和快速切页报错。
- macOS 和 Windows 改为从每个版本附带的小文件检查更新，不再依赖 GitHub 接口；多人共用的网络用光了 GitHub 每小时的查询次数时，不会再更新失败。macOS 上遇到 GitHub 限制检查次数时会说明原因和多久后可重试，其他更新错误会显示 HTTP 状态码。
- 反馈问题：应用或推理引擎意外退出后，下次启动会提示反馈。“设置 › 日志 › 反馈问题”导出诊断包（新增推理引擎的错误输出和系统崩溃报告），并打开已填好版本、系统、内核和最近错误码的 GitHub issue。

## [0.0.47] - 2026-11-28

### English

- Preserve the Scheduler backend image catalog when a VOS package reuses verified runtime images. Deploying to compute nodes uses the image listed for its Profile.

### 简体中文

- 安装包复用已验证的运行时镜像时保留 Scheduler 后端镜像目录。向分节点部署时使用对应 Profile 的镜像。

## [0.0.46] - 2026-11-28

### English

- Use the standard VOS hardware Profile names in the installer and expose Jetson Thor and DGX Spark as distinct CUDA choices. During upgrades, preserve the app storage and select the new name for the existing backend.

### 简体中文

- 安装器使用统一的 VOS 硬件 Profile 名称，分别提供 Jetson Thor 和 DGX Spark 的 CUDA 选项。升级时保留应用存储，并为现有后端选择对应的新名称。

## [0.0.45] - 2026-11-28

### English

- Fix the deployment model preparation endpoint so the node’s Verify and Register action reaches the model registration handler.
- Keep copied model sidecars adjacent to the native model during remote execution.

### 简体中文

- 修复节点部署的模型准备接口，让「准备并登记」操作进入模型登记流程。
- 远端执行使用已复制的权重时，保持原生模型与配套文件位于同一目录。

## [0.0.44] - 2026-11-28

### English

- Select a node for workbench jobs, including dubbing, music and sound effects, score rendering, character previews, melody tools and lyric alignment. The workbench checks the actual execution node before publishing results.

- Choose the primary node or a registered remote deployment directly in the speech recognition, speech synthesis and speaker forms. One deployment manager prepares model weights using NFS, copy or automatic selection and reports progress.

### 简体中文

- 工作台的配音、音乐、音效、编曲、角色试听、旋律工具和歌词对齐支持选择节点。回填结果前校验实际执行节点。

- 在语音识别、语音合成与声纹表单直接选择主节点或已登记的分节点。同一个节点部署管理面板支持 NFS、传输和自动选择，并显示模型准备进度。

## [0.0.43] - 2026-11-27

### English

- Deploy, prepare and register remote SenseVoice backends inside V-Voice. In Speech Recognition, select the model and execution node, transcribe an audio file, and check the actual node in the result. Administrators can explicitly request direct admission for one transcription.

### 简体中文

- 在 V-Voice 内向所选节点部署后端、准备并登记 SenseVoice。语音识别支持选定模型和执行节点后上传音频，结果显示实际执行节点。管理员可对单次请求选择直接放行。

## [0.0.42] - 2026-11-27

### English

- Publish verified images for all six VOS Profiles.
- Use SenseVoice with CUDA on DGX Spark. Requests wait for the selected node and report the actual node and executor.

### 简体中文

- 为六个 VOS Profile 提供经过校验的镜像。
- 支持在 DGX Spark 上使用 CUDA 执行 SenseVoice 转写。请求在所选节点排队，转写回执返回实际节点和执行器。

## [0.0.41] - 2026-11-27

### English

- Discover ready SenseVoice backends by node and submit a one-shot transcription to an explicit deployment. The response identifies the actual executor and node.

### 简体中文

- 可按节点查询就绪的 SenseVoice 后端，指定部署执行整句转写，并在回执中核对实际执行器与节点。

## [0.0.40] - 2026-11-22

### English

- The V-yovoice DSH plugin can turn supplied text into speech through V-Voice's public TTS API. Choose a ready TTS model and default voice in the plugin, optionally use another advertised voice or supported voice-design/emotion controls in chat, and play or download the saved WAV from the conversation card. Existing transcription settings and tools remain compatible. The plugin supports DSH 0.2.2-rc.3 and retains the declared 0.2.2-rc.2 range.
- Realtime dialogue with Haru now runs on the AMD CUDA and Thor profiles as well as Jetson / L4T. The speech.cpp worker is built for each profile's CUDA architecture, both new profiles passed a real model session, and CPU-only profiles continue to hide the entry.
- Realtime dialogue now allows up to 90 seconds for a cold model start when the GPU is shared with other workloads.

### 简体中文

- V-yovoice DSH 插件可通过 V-Voice 公开 TTS 接口把指定文本转换为语音。在插件中选择已就绪的 TTS 模型和默认音色，对话中可改用该模型提供的其他音色或使用支持的声音设计/情绪参数，并在会话卡片中播放或下载保存的 WAV。现有转写配置和工具保持兼容；插件支持 DSH 0.2.2-rc.3，并保留声明的 0.2.2-rc.2 兼容范围。
- Haru 实时对话除 Jetson / L4T 外，现也支持 AMD CUDA 与 Thor profile。speech.cpp worker 会按各 profile 的 CUDA 架构编译，两个新增 profile 均通过真实模型会话，纯 CPU profile 仍不显示该入口。
- GPU 与其他任务共享时，Haru 冷启动现最长等待 90 秒。

## [0.0.39] - 2026-11-20

### English

- Translate timed story subtitles with a V-Scheduler chat model, review each line, generate at the original timecodes, and export an MP4 with original and dubbed audio tracks plus subtitles.
- Keep the selected sidebar item aligned when scrolling and show shared model update progress while the installed weights remain available.

### 简体中文

- 故事配音可通过 V-Scheduler 翻译带时间码的字幕，逐句校对后按原时间码生成配音，并导出带原声、配音与字幕的 MP4。
- 修复侧栏滚动后选中高亮错位，共享模型更新期间显示下载与校验进度。

## [0.0.38] - 2026-11-18

### English

- Real-time dialogue with Haru is available for the Jetson / L4T profile: choose Chinese or English, one of three preset characters, and talk hands-free through the browser microphone. The model is loaded on demand, stays warm for a configurable idle period, and runs only one conversation on the device at a time.
- The microphone is prepared before a session starts, and generation latency is checked only after the model emits its first output frame. Time spent listening to or processing the first utterance no longer causes a false one-second delay error; failed sessions release their model residency immediately.
- Realtime dialogue labels follow every supported V-Voice interface language, including Japanese, Korean, German, French, Spanish, Italian, Portuguese, Russian and Vietnamese.
- The first release is validated only on tc207. AMD CUDA and Thor 0.0.38 images are built for the remaining V-Voice changes but do not expose the realtime dialogue entry; AMD CPU, ARM CPU and generic ARM CUDA profiles continue to use the existing 0.0.37 images.

### 简体中文

- 新增 Haru 实时对话：Jetson / L4T profile 可选择中文或英文及三种预设角色，通过浏览器麦克风进行免提对话。模型按需加载，会话结束后按设置热保留一段时间；同一设备同时只能进行一场对话。
- 会话开始前先准备麦克风，收到模型首帧输出后才检查生成延迟。首轮说话和模型思考时间不再误报“落后超过一秒”；会话失败会立即释放模型驻留。
- 实时对话界面已覆盖 V-Voice 支持的全部界面语言，包括日语、韩语、德语、法语、西班牙语、意大利语、葡萄牙语、俄语和越南语。
- 首版仅在 tc207 完成验证。AMD CUDA 和 Thor 的 0.0.38 镜像包含本次其他更新，但不显示实时对话入口；AMD CPU、ARM CPU 和通用 ARM CUDA profile 继续使用已有的 0.0.37 镜像。

## [0.10.0] - 2026-12-01

### English

- New voice model CosyVoice 3 (0.5B, Q8 2.26 GB): clones a reference voice in Chinese, English, Japanese, Korean, German, Spanish, French, Italian, Russian and Cantonese. Add the reference transcript to stay closer to the original, or write a delivery instruction such as "请用广东话表达。" to change dialect, emotion or pace. Speed is under Advanced.
- Inference engine upgraded to audio.cpp v0.9.7 (required by CosyVoice 3). The Linux build works again on Ubuntu 24.04 and other systems with glibc 2.38 or later, and the `.deb` now declares that requirement so `apt` refuses older systems up front. Click Upgrade to v0.9.7 in Settings › Inference engine; downloaded models do not need downloading again.
- Model downloads queue up: clicking Download while another model is downloading adds it to the queue, and queued downloads can be paused or cancelled.
- Report a problem: after the app or engine stops unexpectedly, yovoice offers to report it on next launch. Settings › Logs › Report a problem exports a diagnostics package with the engine's error output and system crash reports, and opens a pre-filled GitHub issue.
- macOS and Windows check for updates through a small file published with each release instead of the GitHub API, so shared networks that hit GitHub's hourly limit no longer fail to update.
- New AI services OpenCode Zen (pay as you go) and OpenCode Go (subscription); the model list only shows models the selected protocol can call when the gateway says so.
- Songs with unaligned lyrics show Align lyrics in the player bar; if the alignment model is missing, it opens Settings to download it.
- Windows: the title bar, menus and native dialogs follow the active theme, including dark themes and system appearance changes, and launch without a white flash.
- Fixes: Transcribe to MIDI now says no notes were recognized instead of reporting an unreadable MIDI file.

### 简体中文

- 新增语音模型 CosyVoice 3（0.5B，Q8 2.26 GB）：克隆参考音色，支持中、英、日、韩、德、西、法、意、俄语和粤语。填写参考原文更贴近原声，也可以写演绎指令（如“请用广东话表达。”）改变方言、情绪或语速；语速在“高级”里调。
- 推理内核升级到 audio.cpp v0.9.7（CosyVoice 3 需要）。Linux 版在 Ubuntu 24.04 等 glibc 2.38 及以上的系统上恢复可用，`.deb` 也声明了这一要求，旧系统在 `apt` 安装时就会提示。在“设置 › 推理引擎”点“升级到 v0.9.7”即可，已下载的模型不用重新下载。
- 模型下载可以排队：一个模型在下载时点别的“下载”会加入队列，排队中的任务可以暂停或取消。
- 反馈问题：应用或推理引擎意外退出后，下次启动会提示反馈。“设置 › 日志 › 反馈问题”导出带引擎错误输出和系统崩溃报告的诊断包，并打开已填好信息的 GitHub issue。
- macOS 和 Windows 改为从每个版本附带的小文件检查更新，不再依赖 GitHub 接口，多人共用网络用光 GitHub 每小时查询次数时也能正常更新。
- 新增 AI 服务 OpenCode Zen（按量计费）和 OpenCode Go（订阅套餐）；网关标明接口时，模型列表只显示当前协议能调用的模型。
- 有歌词、还没对齐的歌曲在播放栏直接显示“对齐歌词”；没下载对齐模型时点它会带你去设置下载。
- Windows：标题栏、菜单和原生对话框跟随当前主题（包括深色主题和系统外观切换），启动时不再闪白。
- 修复：“转为 MIDI”没听出音符时改为提示没有识别出音符，不再误报无法读取 MIDI 文件。

## [0.9.0] - 2026-11-22

### English

- Fix data loss: generating speech no longer deletes older takes after ten versions. API history and completed story takes are also kept until you delete them.
- New speech model Audio8 TTS Realistic 0.6B (Q8 / BF16): default voice and voice cloning in 11 languages with automatic detection, 44.1 kHz output; cloning needs the reference transcript.
- Ming 3.0 TTS adds control modes: built-in voices from a list (some with emotion variants), emotion, dialect (Cantonese, Sichuan-Chongqing), speed / pitch / volume and free-form instructions, plus tags such as [Laughter] in the text. Qwen3 CustomVoice labels its optional instructions as style guidance.
- Reference audio: drag in a file or pick generated speech from history, audition it, select an excerpt and edit its transcript. Saved references keep their source and still work after the original generation is deleted. The picker says when the library is empty or a search finds nothing.
- Generation history shows model tags and a read-only view of the saved text, time, seed and parameters, with JSON export.
- Story narration evens out each line's loudness as it is generated. Importing a book recognizes “Name: line” scripts and casts each name as a role, and Import book is also in the New project menu.
- Sharing a song to the community can skip lyrics, so unaligned lyrics no longer hold up sharing.
- Scores: exporting large scores to MIDI is faster, stem export refuses to overwrite existing files, and cancelling rendering stops promptly without saving a WAV.
- CLI model downloads use the saved download source; a failed download no longer changes it.
- macOS: switching the interface language relabels the whole menu bar right away. Windows: when GitHub rate-limits update checks, the app says so and when to try again.
- Fixes: Linux freezing on WebKitGTK 2.50 when opening the Model menu or leaving Settings, and the first-run tour spotlight on Linux; the microphone staying on after quickly cancelling a recording or leaving the page; dropped characters when typing fast in a draft; enabling the Local API right after changing its port; clipped labels in Expression options, the Speech sidebar and Settings › Assets tables; errors when switching pages quickly.

### 简体中文

- 修复音频丢失：语音生成不再在十个版本后删除较早的版本；接口历史和已完成的故事逐句版本也一直保留，直到你自己删除。
- 新增语音模型 Audio8 TTS Realistic 0.6B（Q8 / BF16）：默认音色与音色克隆，自动识别 11 种语言，44.1 kHz 输出；克隆需填写参考原文。
- Ming 3.0 TTS 新增控制方式：从列表选内置音色（部分可选情感）、情感、方言（粤语、川渝话）、语速 / 音高 / 音量和自由指令，正文可插入 [Laughter] 等标签。Qwen3 CustomVoice 的可选指令改称“风格指导”。
- 参考音频：可以拖入文件，或从生成历史里选语音，试听、截取节选并编辑原文；保存的样本保留来源，删除原生成记录后仍可使用。参考音频库为空或搜索没有结果时会提示。
- 生成历史显示模型标签，可查看保存的文字、时间、随机种子与参数，并导出 JSON。
- 故事配音逐句生成时统一响度；导入小说能识别“角色：台词”格式的剧本并按名字分角色，“新建作品”菜单里也能直接导入小说。
- 分享歌曲到社区时可以不带歌词，歌词没对齐也能直接分享。
- 编曲：大谱子导出 MIDI 更快，分轨导出不再覆盖已有文件，取消渲染后及时停止、不保存 WAV。
- 命令行下载模型沿用已保存的下载来源，下载失败不再改动它。
- macOS 切换界面语言后整个菜单栏立即换成新语言；Windows 上 GitHub 限制更新检查时，会说明原因和可重试的时间。
- 修复：Linux 在 WebKitGTK 2.50 上打开模型菜单或离开设置时卡死，以及首次引导的聚光遮罩错位；快速取消录音或离开页面后麦克风仍开着；快速输入作品正文时丢字；改完本地接口端口后马上开启不生效；演绎选项、语音侧栏和“设置 › 资源”表格的文字被截断；快速切换页面时报错。

### 贡献者 / Contributors

@leemysw @david-bowiegxw

## [0.0.37] - 2026-11-15

### English

- Share songs to the yovoice community from the player or version menu: sign in through your browser, add a title, tags and a license, and the version goes up for review with its aligned lyrics. Reference voices are never included. Ocho offers to share a song once it finishes, and Settings › Community lists what you have shared and its review status.
- Song covers are drawn from the song's own loudness, the same as on the community page, and are embedded in exported FLAC and M4A files and used for library records.
- Keyboard shortcuts: a new Settings › Keyboard shortcuts tab lists every shortcut by area. Change keys, see conflicts and system-reserved keys, restore defaults, turn areas off, and export or import with a preview. Press ⌘/ (Ctrl+/) to see the shortcuts for the current page. Shortcuts no longer fire behind dialogs, swallow ⌥ / AltGr characters or interfere with typing, and some defaults moved off system and input-method keys.
- Six themes in Settings › General › Appearance: Paper, Ink, Lagoon, Sand, Sage and Abyss. Match system uses Paper or Ink, and the macOS title bar follows the theme.
- Transcribing a video keeps the picture: it plays on top with the current subtitle, the lines scroll below. Transcript editing gains continuous playback that skips long silences, undo and redo, and Delete at the end of a line to join the next one.
- New speech recognition models: Qwen3 ASR 1.7B, Confucius4-R2T2 and Parakeet TDT 0.6B v3 (the last two need engine v0.9.3). Settings › Models brings all model kinds into one tab and opens on a Defaults sub-tab, where you choose the recognizer and the vocal separation used for lyric alignment — HTDemucs 6-stem is a much faster option than the default BS-RoFormer.
- Smart lyric alignment is faster and more accurate: aligning again reuses separated vocals, long songs no longer drift toward the end, and bracketed notes in lyrics such as sound effects are skipped (songs with such notes need aligning again).
- Story narration can even out role volumes when exporting a track, and Balance role levels keeps the differences you set between lines of the same role.
- The song player's top bar is lighter, with a stop button on the lyric tools while aligning. The bottom player is tidier, and in single-track projects the buttons beside play switch to the previous or next version.
- Speech generation shows loading, synthesis and saving separately, with model residency, idle unloading and streamed audio duration.
- Fixes: Windows updates no longer leave `.yovoice-update.*` folders behind; the sidebar button no longer stays in the macOS title bar over the player; long style tags in the music inspector wrap instead of overflowing; dialog backgrounds are no longer blurred into blocks on macOS.

### 简体中文

- 修复修改本机接口端口后直接点击启用无效的问题，现在单击即可在新端口启动接口。
- 加快大型乐谱导出 MIDI 的速度，导出内容保持不变。
- 可以从播放器或版本菜单把歌曲分享到 yovoice 社区：在浏览器里登录，填写标题、标签和使用许可后连同对齐过的歌词提交审核，参考音色不会上传。歌曲生成好后 Ocho 会提示分享；设置 › 社区里可以查看分享过的作品和审核状态。
- 歌曲封面按这首歌自己的响度起伏来画，和社区页一致；导出的 FLAC、M4A 和作品库唱片封套都用这张封面。
- 快捷键：设置新增“快捷键”标签，按功能区列出全部快捷键，可修改、提示冲突与系统占用、恢复默认、按功能区关闭，导入导出时先预览变化；任意页面按 ⌘/（Ctrl+/）查看当前页可用的快捷键。快捷键不再作用到弹窗背后、不再吞掉 ⌥ / AltGr 打的字符或妨碍打字，部分默认按键避开了系统和输入法。
- 设置 › 常规 › 外观新增纸白、夜墨、青岸、宣纸、苔绿、深海 6 套主题，默认跟随系统用纸白或夜墨，macOS 标题栏也跟着换色。
- 转写视频时保留画面：上面播放画面并叠加当前字幕，下面滚动字幕。转写编辑支持连续播放并跳过长静音、撤销重做，以及在行尾按 Delete 合并下一行。
- 新增语音识别模型 Qwen3 ASR 1.7B、Confucius4-R2T2 和 Parakeet TDT 0.6B v3（后两个需要 v0.9.3 内核）。“设置 › 模型”把各类模型合到一个标签，首先打开“默认模型”子页，可选语音识别模型和歌词对齐用的人声分离；HTDemucs 6-stem 比默认的 BS-RoFormer 快很多。
- 歌词“智能对齐”更快更准：再次对齐直接用已分离的人声，长歌后半段不再错位，歌词里括号括起来的音效等注释不参与对齐（有这类注释的歌需要重新对齐）。
- 故事配音导出音轨时可以统一各角色音量；“均衡角色音量”保留同一角色几句之间手动调的差别。
- 歌曲播放页顶栏更轻，对齐时歌词工具按钮变成停止按钮；底部播放器更紧凑，单轨作品里播放键两侧改为切换上一版、下一版。
- 语音生成分别显示加载、合成和保存阶段，以及模型驻留、空闲卸载和流式收到的音频时长。
- 修复：Windows 更新不再留下 `.yovoice-update.*` 文件夹；macOS 播放页标题栏不再残留侧栏按钮；音乐检查器里较长的风格标签换行，不再超出面板；macOS 上弹窗背后的页面不再糊成方框。

## [0.0.36] - 2026-11-15

### English

- Settings › General › Appearance offers six themes: Paper, Ink, Lagoon, Sand, Sage and Abyss, two of them dark. The default, Match system, uses Paper in light mode and Ink in dark mode. On macOS the title bar follows the theme too.
- Transcript editing: line playback can carry on to the next line (Continuous playback, on by default) and skips long silences. Ctrl+Z / ⌘Z undoes and Ctrl+Shift+Z, Ctrl+Y or ⇧⌘Z redoes. Delete at the end of a line joins the next one, and on macOS Ctrl+H / Ctrl+D also join lines.
- Transcribing an MP4, MOV or WebM video now keeps the video and shows it next to the subtitles, with the current line on the picture; videos that can't be played fall back to audio only.
- Speech generation distinguishes model loading from synthesis and saving, shows model residency and automatic idle unloading, and reports received audio duration and chunk counts during streaming; requests without a known total use an indeterminate progress bar.

- Share a song to the yovoice community from the player or version menu. Sign in through your browser, add a title, tags and a license, and the version is uploaded for review. Reference voices are never included. Settings lists what you have shared, with its review status, and lets you delete it.

- Introduce the single installable `@ictrek/dsh-tool-v-yovoice` plugin base and migrate the proven transcription flow while preserving existing tools, profile settings, sessions and playback.
- Keep the legacy `tool-audio-transcription` loader entry for compatibility while adding shared capability, operation, artifact, service and configuration foundations for later V-yovoice features.
- Support the audio transcription plugin on DSH 0.2.2-rc.1 and 0.2.2-rc.2, including restoration of saved transcripts.
- Prepare the audio transcription plugin for publication under an ICTREK package name.

- When adding reference audio, choose and preview a section of the original recording before saving it as a voice.
- Export audio as FLAC (lossless) or M4A (AAC 256 kbps) as well as WAV, with title, lyrics, cover and an AI-generated note in the tags; version exports can also target audiobook, podcast or video loudness.
- YuE2 adds Top P / Top K / repetition penalty for score writing, hum-to-score, style-from-image, re-singing only changed bars, up to 4 candidate takes and LoRA adapters.
- Music versions can separate stems with the optional HTDemucs 6-stem model, export all stems with DAW-friendly names, and transcribe to MIDI with the optional MuScriptor model.

- Stem studio: a full-screen view plays all separated stems in sync with per-track waveform, volume, mute and solo; stems can be exported, re-separated or deleted.
- The melody score can be zoomed, edited and hand-written, with per-track audition in the score view.
- Models replaced by a catalog update can be rolled back to the earlier version from Settings.
- Interface: smoother view transitions, a resizable inspector and lower idle CPU.

- On Windows, custom data folders with Chinese characters in their paths are now read correctly at startup.
- On macOS, “Style from image” now lets you choose PNG, JPEG and WebP images. Other file pickers also use the formats accepted by each import action.
- Transcripts are now saved and listed like your other work. Open one to edit the subtitles as plain text: Enter splits at the cursor, Backspace at the start of a line joins it to the line above. You can also find and replace, undo, and play a line from the original audio, and changes save automatically. You can also record directly on the Transcribe page.
- The progress bar for transcription, lyric alignment, rendering and similar tasks no longer shows step counts as file sizes (such as “4 B / 11 B”).
- On macOS, when the window fails to load, the app now checks the local service directly and writes the result to `host.log`, making it easier to tell whether a proxy or security tool is blocking it.
- Transcribe now accepts audio and video files up to 4 GB and 1 hour by default, so videos no longer need converting to audio first. Both limits, plus how subtitles are split into lines (characters and seconds per line, pause length), can be changed in Settings › General › Transcribe.
- Transcript lines no longer leave the last one or two characters of a sentence on a line of their own.
- The `yovoice generate` CLI now makes songs and sound effects with ACE-Step, YuE2 and Stable Audio 3: `--text` is the style, with `--lyrics`/`--lyrics-file` and `--instrumental`. YuE2 returns the score it used, which you can edit and pass back with `--abc-file`. The Agent Skill gains a music reference and now lists Kokoro.
- New CLI commands: `yovoice transcribe` turns audio or video into SRT, WebVTT, text or JSON subtitles; `yovoice separate` splits a song into six stems; `yovoice to-midi` converts a song to MIDI or an editable score. The Agent Skill covers all three.
- With ModelScope selected as the download source, YuE2, SheetSage2, Ming 3.0 TTS, Phonon and ACE-Step 1.5 XL Turbo (BF16) now download from ModelScope instead of falling back to hf-mirror.
- YuE2 songs vary more: Write score now uses a new random seed each time instead of returning the same score for the same lyrics and style. Instrumentals without lyrics no longer always follow one form. The style can be up to 2000 characters, so you can describe how a song unfolds, and Ocho writes YuE2 styles and section tags that way. The default score-writing settings shown match the official ones.
- For YuE2 the right panel has a new Song shape section: pick the sung language, tempo, and how the song opens, builds and ends, and the matching phrases are added to the style. Ocho also checks your earlier songs and steers new ones away from the same genre and tempo.
- Transcripts are saved and listed like your other work. Edit subtitles as plain text: Enter splits a line, Backspace at the start joins it, with find and replace, undo and line playback; changes save automatically. You can record on the Transcribe page, pick the track of multi-track files, and turn on loudness normalization or vocal isolation for quiet recordings or background music.
- Transcribe accepts audio and video up to 4 GB and 1 hour by default; the limits and how lines are split can be changed in Settings › General › Transcribe. Lines no longer leave the last characters of a sentence on their own.
- Local models: scan a folder and register the matching models in one step, or convert IndexTTS 2.0 / 2.5 checkpoints on your device. Imports show verification progress and catch a wrong IndexTTS version early.
- Model downloads can be paused, resumed and cancelled one by one and keep their version. Updates verify the whole new package before replacing the old one, and choosing an existing download folder recovers verified packages in the background.
- Starting with the next update, macOS and Windows download a much smaller patch when you are on the previous stable version; if the patch can't be applied, the full package is used.
- CLI: `yovoice generate` now makes songs and sound effects with ACE-Step, YuE2 and Stable Audio 3, and new `yovoice transcribe`, `yovoice separate` and `yovoice to-midi` commands turn audio into subtitles, stems and MIDI. The Agent Skill covers them all.
- YuE2 songs vary more: a new seed for every score, more song forms for instrumentals, styles up to 2000 characters, and a new Song shape section for language, tempo and structure. Ocho steers new songs away from the genre and tempo of earlier ones.
- With ModelScope as the download source, YuE2, SheetSage2, Ming 3.0 TTS, Phonon and ACE-Step 1.5 XL Turbo (BF16) download from ModelScope too.
- Progress bars follow the app theme and no longer show step counts as file sizes.
- Fixes: custom data folders with Chinese characters on Windows; choosing PNG, JPEG and WebP images for “Style from image” on macOS, with each import dialog filtering its own formats; a `host.log` check of the local service when the macOS window fails to load.

### 简体中文

- 设置 › 常规 › 外观新增 6 套主题：纸白、夜墨、青岸、宣纸、苔绿、深海，其中夜墨和深海是深色。默认“跟随系统”，系统浅色时用纸白，深色时用夜墨；macOS 的标题栏也会跟着换色。
- 转写编辑：试听一行时可以接着播下一行（“连续播放”，默认打开），并跳过较长的静音；支持 Ctrl+Z / ⌘Z 撤销，Ctrl+Shift+Z、Ctrl+Y 或 ⇧⌘Z 重做；在行尾按 Delete 与下一行合并，macOS 上 Ctrl+H / Ctrl+D 同样可以合并。
- 转写 MP4、MOV、WebM 视频时会保留视频，在字幕旁边显示画面，并在画面上叠加当前字幕；无法播放的视频改为只播放声音。
- 语音生成分别显示模型加载、合成和保存阶段，展示模型驻留与空闲卸载状态；流式生成显示实际收到的音频时长与片段数，没有已知总量的请求使用等待态进度条。

- 可以把歌曲分享到 yovoice 社区：在播放器或版本菜单里选择“分享到社区”，在浏览器里登录，填写标题、标签和使用许可后上传并提交审核；参考音色不会随歌曲上传。设置里可以查看自己分享的作品和审核状态，也可以删除。

- 新增单插件 `@ictrek/dsh-tool-v-yovoice` 底座，并迁移已跑通的音频转写；保留现有工具、profile 配置、会话和播放兼容。
- 首版继续使用旧 `tool-audio-transcription` Loader 标识，同时加入后续能力共用的 capability、operation、artifact、服务请求和配置底座。
- 音频转写插件支持 DSH 0.2.2-rc.1 和 0.2.2-rc.2，并可恢复已保存的转写原文。
- 准备将音频转写插件以 ICTREK 包名发布。
- 添加参考音频时，可在原录音上选段并试听，再保存为音色。
- 导出音频新增 FLAC（无损）和 M4A（AAC 256 kbps），写入标题、歌词、封面并注明 AI 生成；版本导出可选有声书、播客或视频平台响度。
- YuE2 新增写谱 Top P / Top K / 重复惩罚、哼唱扒谱、看图取风格、按改动小节局部重唱、一次最多 4 个候选及 LoRA。
- 音乐版本可用可选 HTDemucs 6 轨模型分离音轨、按 DAW 习惯导出全部分轨，并用可选 MuScriptor 模型转为 MIDI。
- 分轨工作台：全屏同步播放各分轨，逐轨显示波形、音量、静音和独奏；分轨可导出、重新分离或删除。
- 旋律谱支持放大编辑和手写，并可在编曲视图逐轨试听。
- 经模型目录更新替换过的模型可在设置里回退到旧版本。
- 界面过渡更连贯，右侧检查器可拖动调宽，空闲时更省 CPU。


- 修复 Windows 启动时可能把含中文的自定义数据目录误报为不存在的问题。
- 修复 macOS「看图取风格」无法选择 PNG、JPEG 和 WebP 图片的问题，其他导入窗口也按各自支持的格式筛选文件。
- 语音转写的结果会保存下来，像作品一样列出。打开后像改文档一样编辑字幕：回车在光标处拆分，行首退格与上一行合并，也可以查找替换、撤销，点时间试听原音频，改动自动保存；转写页也可以直接录音。
- 修复语音转写、歌词对齐、渲染等任务的进度条把段数显示成文件大小（如“4 B / 11 B”）的问题。
- macOS 窗口加载失败时会直接检查本地服务，并把结果写入 `host.log`，便于判断是否被代理或安全软件拦截。
- 语音转写默认支持 4 GB、1 小时以内的音频和视频文件，视频不必先转成音频；文件与时长上限，以及字幕每行字数、每行时长和停顿换行，都可以在“设置 › 常规 › 语音转写”里调整。
- 修复转写字幕偶尔把一句话最后一两个字单独断成一行的问题。
- 命令行 `yovoice generate` 支持用 ACE-Step、YuE2 和 Stable Audio 3 写歌和生成音效：`--text` 写风格，配合 `--lyrics`/`--lyrics-file`、`--instrumental`；YuE2 会返回所用的旋律谱，改谱后用 `--abc-file` 再生成。Agent Skill 新增音乐参考，并补上 Kokoro 模型说明。
- 命令行新增 `yovoice transcribe`（把音频或视频转写为 SRT、WebVTT、文本或 JSON 字幕）、`yovoice separate`（把歌曲分成六轨）和 `yovoice to-midi`（把歌曲转为 MIDI 或可编辑的乐谱），Agent Skill 同步说明。
- 下载来源选 ModelScope 时，YuE2、SheetSage2、Ming 3.0 TTS、Phonon 和 ACE-Step 1.5 XL Turbo（BF16）改从 ModelScope 下载，不再转到 hf-mirror。
- YuE2 歌曲更多变：「写旋律谱」每次换一个随机种子，同样的歌词和风格不再总写出同一份谱；不填歌词的纯音乐不再总是同一种曲式；风格描述最多 2000 字，可以写歌曲怎样展开，Ocho 也会这样写风格和段落标记；写谱参数显示的默认值与官方一致。
- YuE2 右侧面板新增“歌曲展开”：选择演唱语言、速度以及开场、展开和结尾的方式，对应的描述会加进风格；Ocho 写新歌时也会对照已有作品，避开相同的流派和速度。
- 语音转写结果像作品一样保存和列出。像改文档一样编辑字幕：回车拆分、行首退格合并，可查找替换、撤销、点行试听，改动自动保存。转写页可直接录音；多音轨文件可选择音轨；可选响度归一化和预先提取人声，应对音量偏小或带背景音乐的录音。
- 语音转写默认支持 4 GB、1 小时以内的音频和视频，上限和字幕断行方式可在“设置 › 常规 › 语音转写”调整；不再把一句话最后一两个字单独断成一行。
- 本地模型：扫描目录后一次确认并登记匹配的模型，也可在本机把 IndexTTS 2.0 / 2.5 检查点转换为可用模型。导入时显示校验进度，并提前提示 IndexTTS 版本选错。
- 模型下载可逐个暂停、继续和取消，并保留所选版本。更新完整校验新包后才替换旧包；重新选择已有的下载目录时，会在后台校验并恢复已有模型包。
- 从下一次更新起，macOS 和 Windows 在上一正式版上升级只需下载体积小得多的差分包；补丁无法应用时自动改用完整更新包。
- 命令行：`yovoice generate` 支持用 ACE-Step、YuE2 和 Stable Audio 3 写歌和生成音效；新增 `yovoice transcribe`、`yovoice separate` 和 `yovoice to-midi`，把音频转成字幕、分轨和 MIDI。Agent Skill 同步说明。
- YuE2 歌曲更多变：每次写谱换新种子，纯音乐曲式更丰富，风格描述最多 2000 字，新增“歌曲展开”可选语言、速度和结构；Ocho 写新歌时会避开已有作品的流派和速度。
- 下载来源选 ModelScope 时，YuE2、SheetSage2、Ming 3.0 TTS、Phonon 和 ACE-Step 1.5 XL Turbo（BF16）也从 ModelScope 下载。
- 进度条统一使用应用主题，不再把段数显示成文件大小。
- 修复：Windows 含中文的自定义数据目录启动时被误报为不存在；macOS「看图取风格」无法选择 PNG、JPEG 和 WebP，各导入窗口改按自身支持的格式筛选；macOS 窗口加载失败时把本地服务检查结果写入 `host.log`。

## [0.0.35] - 2026-11-10

### English

- Resume or cancel model downloads safely; recover verified models from a selected directory and keep installed models usable during updates.
- Add desktop synthesis controls and live speech playback.
- Import existing local model packages, improve resumed downloads and honor Kokoro speaking rate.
- Keep feature tour cards inside the window so controls remain accessible.
- Allow only same-origin embedded API pages so VOS documentation can load.
- Complete VOS API workflows, response fields, identity boundaries, scheduling errors and cancellation documentation; preserve existing speech and workbench APIs.
- Add server-side complete-file ASR uploads with bounded FFmpeg decoding, mono conversion, VAD/model-aware splitting, per-part Scheduler admission, ordered text merging, explicit completeness and deterministic cache identity. Existing single-part APIs remain unchanged.
- Add the independently installable v-harness audio transcription plugin, with session-scoped transcription tools, a waveform player, complete original text and a pinned-source local build.

### 简体中文

- 模型下载支持安全续传和取消；切换目录后可找回已校验模型，更新期间保留原模型。
- 桌面端新增推理参数设置与语音实时试听。
- 支持导入现有本地模型包，改进断点续传并修复 Kokoro 语速设置。
- 功能引导卡片保持在窗口内，确保操作按钮可见。
- 仅允许同源内嵌 API 页面，修复 VOS 文档被浏览器拦截的问题。
- 补齐 VOS API 流程、返回字段、身份边界、调度错误与取消说明，保留现有语音和工作台接口。
- 新增服务端全文件音频转写：有界 FFmpeg 解码、单声道转换、VAD 与模型限制分段、逐段调度准入、顺序合并文本、明确完整性和可复现缓存标识；原有单段接口保持不变。
- 新增可独立安装的 v-harness 音频转写插件，提供会话内转写工具、波形播放器、完整识别原文及锁定源码版本的本地构建。

## [0.0.33] - 2026-11-06

### English

- Fix recognition of existing multi-file models after changing the model directory.
- Sync post-v0.5.0 upstream updates: optional Qwen3 ASR reference recognition, audio transcription and SRT/WebVTT export for desktop speech versions. VOS keeps its existing scheduled speech service; the new desktop tools are not yet enabled in VOS.
- Improve interrupted downloads, resume validation, database backup recovery and shutdown handling; preserve unsaved input and show operation failures in the relevant editor or dialog.

- Integrate upstream v0.5.0 with Ming 3.0 TTS, Voxtral TTS, Plapre 3, XTTS v2, Gradium Phonon and Fish Audio Drama 3; add Stable Audio 3 GGUF music, sound effects, remixing and inpainting. VOS models still require shared weights and device approval.
- Add generated speech, music and sound effects directly to story tracks, and blend two Kokoro voices. VOS imports and remixing only use the current user's confirmed results.
- Upgrade audio.cpp to v0.9.3 and add the upstream desktop CUDA performance option. Preserve installed shared weights during model catalog updates, verify their original checksums and offer administrator updates.
- Improve editor layout, model notices and asset dialogs. Back up existing databases before upgrading while preserving projects, history and lyric timing; VOS retains its speech APIs, model administration and platform language settings.

### 简体中文

- 修复切换模型目录后无法识别已有多文件模型的问题。
- 同步上游 v0.5.0 后续更新：桌面端新增可选 Qwen3 ASR 参考原文识别、音频转写及语音版本的 SRT/WebVTT 字幕导出；VOS 继续使用现有调度语音服务，新桌面工具暂不在 VOS 开放。
- 改进下载中断与续传校验、状态库备份恢复和退出处理；操作失败时保留未保存的输入，并在对应编辑区或对话框提示。

- 合入上游 v0.5.0，新增 Ming 3.0 TTS、Voxtral TTS、Plapre 3、XTTS v2、Gradium Phonon 和 Fish Audio Drama 3；支持 Stable Audio 3 GGUF 音乐、音效、整体改编与局部重绘。VOS 模型仍需共享权重及设备审批。
- 故事配音可直接添加已生成的语音、音乐与音效，Kokoro 可混合两种音色；VOS 导入与改编只使用当前用户已确认成功的结果。
- 推理内核升级至 audio.cpp v0.9.3，纳入桌面 CUDA 性能选项；模型目录更新后保留既有共享权重的使用能力，继续校验原始摘要，并提供管理员更新入口。
- 改善编辑区布局、模型更新提示及素材弹窗；数据库升级前自动备份，保留作品、历史和歌词时间，VOS 继续保留既有语音 API、模型管理与平台语言设置。

## [0.0.32] - 2026-10-28

### 简体中文

- 合入上游 v0.4.1 之后的更新，推理内核升级为 audio.cpp v0.9.2；修复引擎意外退出提示、模型镜像下载和桌面更新兼容性。
- 音乐播放页支持逐字歌词、时间编辑和逐字 LRC 导出，新增可选歌词对齐模型；VOS 对齐任务经过调度审批，成功确认后才更新可见时间戳。
- 改善长音频波形、历史列表和页面切换性能，新增生成音频体检及长录音参考片段建议；浏览器保留直接下载，桌面改进大文件导出和目标响度设置。
- 旧作品在数据库升级前自动备份，保留既有模型、历史和歌词校准；VOS 继续复用系统 Kokoro 发音库，并保留平台鉴权、共享模型和语音服务入口。

### English

- Integrate upstream updates through the post-v0.4.1 checkpoint and upgrade audio.cpp to v0.9.2. Improve engine crash reporting, pinned model mirror downloads and desktop update compatibility.
- Add word-level lyrics, timing editing, word-timed LRC export and an optional lyric alignment model. VOS alignment requires Scheduler approval and publishes timestamps only after confirmed success.
- Improve long-audio waveforms, history lists and page switching; add generated-audio checks and reference excerpt suggestions for long recordings. Preserve browser downloads and improve desktop large-file exports and target loudness controls.
- Back up existing projects before database migration while preserving models, history and lyric calibration. VOS retains system Kokoro libraries, authentication, shared models and speech service entry points.

## [0.0.31] - 2026-10-28

### 简体中文

- VOS 镜像标签改用平台和版本号，支持同一天发布多个版本并保留旧镜像引用。
- 分步构建和发布镜像时，发布步骤需要显式指定与构建相同的版本号；增量构建需要指定已验证的基础镜像。
- VOS 打包时显示安装包版本及各运行配置使用的完整镜像地址，方便核对。
- 合入上游 v0.3.0：支持 12 种界面语言，模型按名称合并并切换精度，改进音乐与编曲操作；保留 VOS 平台语言跟随及现有模型、接口和历史记录。
- 新增 YuE2 旋律规划、SheetSage2 歌曲扒谱及旋律谱编辑、试听；VOS 音乐计算经过 V-Scheduler，模型需下载并获批准后使用。
- 桌面端合入 Ocho 助手、资源整理及日志查看；VOS 继续使用现有服务入口，暂不开放桌面助手的文件和命令执行能力。

### English

- Use platform and version numbers for VOS image tags, allowing multiple releases on the same day while retaining existing image references.
- When building and publishing images separately, specify the same version explicitly for publishing; incremental builds require a verified base image.
- Show the package version and full image references for each runtime profile during VOS packaging.
- Integrate upstream v0.3.0 with 12 interface languages, grouped model precision choices, and improved music and score workflows. Preserve VOS language following, existing models, APIs and history.
- Add YuE2 melody planning, SheetSage2 song transcription, and melody score editing and previews. VOS music computation runs through V-Scheduler and requires downloaded, approved models.
- Integrate the desktop Ocho assistant, asset management and log viewer. VOS retains its existing service entry points; desktop assistant file and command execution remain unavailable there.

## [0.0.30] - 2026-10-27

### 简体中文

初次发布更新 Jetson/L4T 镜像（`l4t_20261027`）。2026-10-28 补发同版本 GitHub 安装包，更新 AMD64 CUDA 镜像（`amd_cu128_20261028`）；其余平台沿用现有镜像。

- 修复 AMD64 CUDA 镜像中 ONNX Runtime 与 sherpa-onnx 在同一进程创建推理会话时可能挂起或崩溃的问题。
- 本地打包自动复用 GitHub CLI 登录，避免查询依赖版本时因匿名 API 限流而失败。
- 修复 Qwen3-ASR 已下载却无法通过输入校准检查的问题；识别页面区分模型文件就绪与当前设备的推理审批，优先选择已获准模型并说明不可用原因。
- 镜像构建脚本新增 `--dry-run`，可预览目标镜像、构建步骤和飞书登记计划，无需实际构建或上传。
- 合入上游 v0.2.1：改进音乐播放与歌词校准、历史版本操作、音频导出命名和长文克隆稳定性；保留现有模型、导入方式、语音历史保留策略及 VOS 调度与模型管理。
- 语音识别页面自动转换并按模型批准范围分段上传音频，显示进度并支持取消；修复已批准的大文件仍被固定 1 MiB 请求体限制拦截的问题，保留逐段调度与输入检查。

### English

The initial release updates the Jetson/L4T image (`l4t_20261027`). The replacement GitHub package dated 2026-10-28 keeps version 0.0.30 and updates the AMD64 CUDA image (`amd_cu128_20261028`); other platforms retain their existing images.

- Fix hangs or crashes when ONNX Runtime and sherpa-onnx create inference sessions in the same process in the AMD64 CUDA image.
- Reuse the local GitHub CLI login when packaging to avoid anonymous API rate limits during dependency verification.
- Accept approved Qwen3-ASR input limits. Distinguish downloaded models from models approved for transcription on the current device, select an approved model by default, and explain unavailable models.
- Add `--dry-run` to preview target images, build steps and Feishu updates without building or uploading.
- Integrate upstream v0.2.1 with improved music playback, lyric timing, history actions, audio export names and long-text cloning. Preserve existing models, imports, speech history retention, and VOS scheduling and model management.
- Prepare and split ASR uploads within approved model limits, with progress and cancellation. Honor approved upload sizes instead of a fixed 1 MiB request cap, while preserving per-part scheduling and validation.

## [0.0.29] - 2026-10-23

### 简体中文
- 原生推理先进入 V-Scheduler 请求级优先队列，等待不重复预约权重；支持有界等待、授权强制申请和原生停止核验。
- 移除实验性的 `make dev-browser` 本地服务与网关开发模式，恢复以 VOS 应用为入口的使用流程。
- 保留接口返回的详细错误提示，便于定位平台服务调用失败。

### English
- Queue native inference by request priority before local execution locks, without duplicate weight reservations; preserve bounded waits, authorized force admission and native-stop verification.
- Remove the experimental `make dev-browser` local service and gateway development workflow; use the installed VOS app for platform features.
- Preserve detailed API error messages to help diagnose platform service failures.

## [0.0.28] - 2026-10-22

### 简体中文
- 精简 AMD64 CUDA 镜像：保留 cuDNN 符号链接，避免重复打包相同库；安装包不再留在历史镜像层中。保持现有模型、接口及 GPU 运行库版本不变。

### English
- Slim the AMD64 CUDA image by preserving cuDNN symbolic links and keeping installation wheels out of image layers, without changing supported models, APIs or GPU runtime versions.

## [0.0.27] - 2026-10-22

### 简体中文
- 移除仅支持 PyTorch 的四个原生音乐模型和独立配乐接口，精简 GPU 运行镜像；保留 ONNX、GGUF 语音与音乐、编曲，已有模型文件和用户作品不删除。
- 各功能页新增「准备模型」，在当前页面下载、暂停或继续准备所需模型，关闭后保留原页面与编辑内容。
- 新增「关于」窗口；修复共享模型下载失败后的重试和状态归属，避免未下载的模型被误报为下载未完成。

### English
- Remove four PyTorch-only music models and the separate native music API, and slim GPU runtime images while retaining ONNX, GGUF speech/music and score workflows. Existing model files and projects are preserved.
- Add Prepare models to feature pages for in-place model download, pause and resume without leaving the current work.
- Add an About dialog and fix shared model download retries and per-model failure status, avoiding incomplete-download warnings for models that were never downloaded.

## [0.0.26] - 2026-10-22

### 简体中文
- 修复已校准的语音识别与说话人组合在使用不同执行器时无法自动接入的问题；继续核验调度器身份及所有模型的执行器审批。
- 语音生成、故事配音、音乐生成和编曲页的模型选择器直接显示所选模型是否就绪，并可在当前页面下载、暂停或继续下载，无需先打开模型管理页。

### English
- Accept calibrated speech and speaker combinations with distinct approved executors, while retaining Scheduler identity and executor approval checks.
- Show whether the selected model is ready directly in the model selector on speech, story dubbing, music generation and score pages, with download, pause and resume actions available without opening model management.

## [0.0.25] - 2026-10-21

### 简体中文
- 自动接入兼容旧版 VOS 应用身份核验，继续严格限制为 V-Scheduler 服务身份。
- 修复旧版 VOS 上选择“跟随 VOS”仍显示浏览器语言的问题；支持平台语言切换，无需刷新页面。
- 尚无就绪语音模型时明确提示先下载模型，避免误报为等待调度器接入。

### English
- Verify the Scheduler service identity on older VOS versions during automatic binding.
- Follow the platform language on older VOS versions and update open pages when the platform language changes.
- Explain when speech models need downloading instead of showing a generic scheduler setup message.

## [0.0.24] - 2026-10-21

### 简体中文
- 推理请求可携带任务优先级、协作让出、请求抢占和管理员强制尝试参数；保持原生退出及模型卸载后释放预算，管理员身份仅在当前请求转交。

### English
- Carry task priority, cooperative preemption consent and verified administrator force-admission intent on inference requests. Preserve native exit and unload barriers without persisting operator credentials.

## [0.0.23] - 2026-10-21

### 简体中文
- 自动登记 V-Scheduler 应用心跳与批准预算；支持从统一接入页面停止语音执行，确认原生退出及权重卸载后释放资源，停止回执可在重启后重试。保留原共享模型目录、输入限制和配乐任务取消机制。

### English
- Automatically register approved executors and heartbeat with V-Scheduler. Stop speech execution from the unified integration page, releasing resources only after native exit and model unloading. Persist confirmed stop receipts for retry after restart, preserving shared models, input limits and music task cancellation.

## [0.0.22] - 2026-10-20

### 简体中文
- VOS 默认接入地址统一为 `v-scheduler`，保留共享模型目录和显式配置；复用 0.0.21 原生镜像，不改变推理运行时及资源设置。

### English
- Prefer the canonical `v-scheduler` VOS endpoints while preserving shared model paths and explicit settings. Reuse the 0.0.21 native images with unchanged inference runtime and resource settings.

## [0.0.21] - 2026-10-19

### 简体中文
- 新增「配乐生成」，整合 V-Music 的 ACE-Step 1.5 Turbo、Stable Audio 3 Small-Music / Medium、MusicGen Small，支持按模型适配的生成参数、WAV/FLAC 试听下载和多语言 API 文档。
- 配乐模型统一纳入创作模型管理，复用公开 ModelScope 权重与 V-Scheduler 共享存储、输入限制和资源调度；界面显示实际审批输入上限并阻止超限请求，与旧 ASR、TTS、声纹及创作审批共存，保留旧接口与上传配置。
- 降低低内存设备 CPU 语音模型卸载后的常驻占用，统一遵循强制 CPU 配置；优化 Stable Audio GPU 权重加载，修复配乐子进程生命周期及各平台运行时依赖。

### English
- Add background music generation with V-Music's ACE-Step 1.5 Turbo, Stable Audio 3 Small-Music / Medium and MusicGen Small, model-aware generation controls, WAV/FLAC playback and download, and multilingual API documentation.
- Unify music model management with public ModelScope weights and V-Scheduler storage, bounded inputs and admission. Display approved input limits and block oversized requests. Preserve existing ASR, TTS, speaker and creation approvals, APIs and upload settings.
- Reduce retained CPU speech memory after unloading, honor CPU model configuration consistently, optimize Stable Audio GPU loading, and fix music worker lifecycle and platform runtime dependencies.

## [0.0.20] - 2026-10-19

### 简体中文
- 修复 L4T 安装配置覆盖强制 CPU 模型列表的问题，保留 Paraformer 默认兼容行为，并允许为低内存设备选择 CPU 推理。

### English
- Honor the configured CPU model list on L4T while retaining the default Paraformer compatibility setting, enabling measured low-memory inference configurations.

## [Earlier integration and upstream notes]

### 简体中文
- VOS 窗口右上角新增“关于”按钮，显示应用版本、App ID、运行配置、推理后端及 V-Scheduler 模型网关连接状态。
- 修复未下载过的模型错误显示“下载未完成”：整仓下载失败不再影响其他精度，只有本模型自己的文件失败才提示。
- 修复共享仓库下载失败后“继续下载”永远被拒绝的问题：改为按当前模型文件重新下载，失败原因直接显示在创建页。
- 模型下载与生成互不阻塞：下载进度单独显示并可单独暂停，正在下载的模型不能移除或用于生成；更换模型目录后自动识别已有完整模型。
- 作品、音色、模型和设置改用 SQLite 数据库保存在数据目录，逐项写入并自动备份；升级时自动导入原 `state.json`，迁移数据目录期间可继续编辑，接口设置与 AI 密钥一并保留。
- 删除作品、历史、音频和清理残留统一按引用登记判断，共享素材不会被误删；启动自检只在确认文件不存在时才移除内容，修复前自动留存快照；存储配置损坏或磁盘已满时明确提示。
- 音频读不到时播放器与时间线直接标出不可用，不再主动弹窗；打开作品只预读音频时长，弹窗背景去掉模糊并修复 macOS 弹窗背后出现边线。
- 本地服务意外停止时可一键重启并补存修改；应用异常退出后不再残留推理进程；修复 Windows 退出、托盘与菜单行为，原生菜单和错误提示支持英文。
- 界面修复：AI 写作栏未配置时统一从“设置 AI”进入；窄屏检查器保持宽屏宽度、不再全屏覆盖正文；创作区变窄时右侧面板自动收起；单页渲染出错只提示该页。

### English
- Add an About button in the top-right VOS titlebar showing the app version, App ID, profile, inference backend and V-Scheduler model gateway connection state.
- Stop reporting never-downloaded models as an incomplete download: a failed whole-repository task no longer affects every precision, only that model's own failed files are reported.
- Fix resume being rejected forever after a shared repository download failed by downloading the selected model files again, and show the failure reason on the creation page.
- Let model downloads and generation run independently, with separate progress and pause, and prevent removing or using a model that is still downloading; recognize complete models after changing the model directory.
- Store works, voices, models and settings in a SQLite database in the data directory with incremental writes and automatic backups; import the previous `state.json` on upgrade, keep editing during a data directory migration, and retain local API settings and AI keys.
- Decide file usage from one reference registry when deleting works, history, audio and leftovers so shared assets are never removed; remove timeline content only when startup checks confirm a file is missing, taking a snapshot before repair; report corrupt storage configuration or a full disk explicitly.
- Mark unavailable audio directly in the player and story timeline instead of popping up a notice, pre-read only the duration when opening a work, and remove the blurred dialog backdrop and the macOS edge line behind dialogs.
- Restart a stopped local service in place and save pending edits, remove leftover inference processes after an abnormal exit, fix Windows exit, tray and menu behavior, and localize native menus and error messages to English.
- Interface fixes: route AI writing setup through AI settings, keep narrow-screen inspectors at desktop width instead of covering the text, collapse the side panel when the creation area is narrow, and show render errors only for the affected page.

- Windows 自动更新在应用已签名时校验更新包的发行者签名，签名不一致时拒绝安装；正式发布配置证书后自动签名应用、服务与安装包。
- 自定义数据目录被删除、改名或所在磁盘未连接时，启动不再静默新建空目录，而是提示重试、退出或新建空目录；运行中数据目录丢失时保存会明确提示目录不存在；迁移后的新目录若是空的不再自动删除旧目录，避免误删唯一一份数据；Windows 退出时作品保存失败也可选择不备份直接退出。
- 新增 Breeze TTS 2（中英，Q4 / Q8 / BF16）：可用文字描述设计音色，或用参考音频和原文克隆并以描述调整语速、情绪和语气；默认缩短分段、限制单段生成长度并在显卡上使用 bf16 推理，减少拖音和长段静音。模型需要 v0.9.1 内核，权重仅限非商业用途。
- 新建作品菜单新增“导入文件配音”：导入 TXT 或 Markdown 文本直接生成语音作品，导入 SRT、VTT、ASS 字幕生成故事作品；自动识别 UTF-8、UTF-16 与 GBK 编码，Markdown 的标记符号会被去掉。
- CLI 新增 `yovoice mcp`，以 stdio 方式提供 MCP，Claude Desktop、Cursor 等本机客户端可直接作为子进程启动，无需令牌；结果直接返回生成音频的本机路径，`upload_voice` 也可按本机路径导入参考音频。
- 设置 › 常规新增“本机接口”：开启后在 127.0.0.1 上提供与 `yovoice serve` 相同的 HTTP / MCP 接口（默认端口 8080，可修改），本机其他软件凭访问令牌即可调用桌面应用里的模型生成语音；令牌可复制、重置，端口被占用时直接提示。
- AI 服务新增 OrcaRouter（兼容 OpenAI 接口）：点“免费连接 OrcaRouter”在浏览器登录并同意授权后自动添加，默认使用免费模型，不用复制密钥；免费模型被拒绝时分别提示还需等待几秒、内容超过免费长度上限或需要绑定 GitHub。
- Windows 与 macOS 应用内更新提示：发现新版本时弹出提示并在侧栏显示下载进度，可查看对应语言的更新内容，下载完成后一键重启更新；设置页新增“版本与更新”，可随时检查更新，更新后首次启动会提示新版本内容。
- 修复语音生成面板中“更多情绪”与“微调情绪”折叠按钮残留边框与背景的问题，统一为轻量幽灵折叠外观。
- 修复缺少乐谱数据的旧编曲作品在启动或打开时导致整个窗口白屏的问题，这类作品会自动补上空乐谱。
- 侧栏导航与新建作品菜单将“语音生成”置于首位（排在“故事配音”上方）；桌面端重新打开时默认展示作品列表（不自动打开内容页），并记住离开前所在的分类页面。
- 参考音频的“使用中”检查不再受生成历史阻断，删除音色时自动清空历史版本中的引用；删除作品时级联清理该作品的所有历史版本、导入的时间线素材及磁盘文件，异常条目和磁盘文件丢失也可正常删除。
- 设置 › 常规新增“存储”分组：直观展示数据目录与各类空间占用（模型、生成音频、参考声音与缓存），支持“更改位置”（带进度条弹窗把数据完整复制到新目录并改写路径，迁移中途失败不影响原目录；完全退出并重新打开后生效，旧目录随后自动删除以释放空间；重启前暂停保存修改，禁止设在应用安装目录或当前数据目录内）与“清理残留”（保护存活作品与时间线素材，回收超过 24 小时的孤儿历史版本与无引用文件）；Windows 全新安装在非系统盘时默认使用安装目录旁的 `yovoice-data` 目录并记住该选择，macOS 同样读取迁移后的数据目录。
- 优化 API 生成音频的生命周期管理：接口高频生成时只保留最新 50 条无所属作品的历史并释放物理音频，时间线仍在使用的版本不受影响。
- 数据生命周期治理：启动时自动修复时间线中指向已缺失版本或素材的悬空片段（此前会导致作品永久无法保存），并在后台自动清理残留，无需手动点击；“清理残留”额外回收故事作品中已被替换且 24 小时未编辑的逐句旧版本，以及 downloads 中超过 24 小时的内核安装包缓存；内核安装完成后立即删除安装包；移除应用下载的模型时同时删除模型文件释放空间，导入的模型仍只解除登记。
- 引用与重复数据治理：重复导入同一工程时复用内容完全相同的参考音频和角色，不再每次堆积副本；删除角色后作品与说话人自动解除关联并保留已复制的设置；字幕作品中被说话人设置覆盖、界面不可见的作品级音色不再阻止删除参考音频，删除时一并清理；启动自检额外清理指向已删除角色或音频的悬空引用；`state.corrupt-*.json` 最多保留 3 份；Windows `host-service.log` 超过 5MB 时滚动切分。
- 更改数据存储位置后自动重启：迁移完成时弹出提示并自动退出、重新打开应用，新目录立即生效，不再需要手动从托盘退出；迁移前先保存界面中尚未落盘的正文，迁移后退出不再因旧目录冻结而报“作品保存失败”。
- 修复迁移数据目录后退出时报 `@yovoice.error.storageRestartRequired`“退出前未能保存作品”且无法退出：旧目录冻结期间的退出保存直接跳过；工作台测试整体隔离用户目录，运行测试不再改写本机 `storage.json`（此前会把真实应用的数据目录指向测试临时目录）。
- macOS 退出时作品保存失败（如运行中删除了数据目录、磁盘已满或外置盘断开）不再只能强制结束：与 Windows 一致提供“备份后退出 / 直接退出 / 返回编辑”，错误提示附带具体原因而非仅显示错误码。
- “当前作品”只存在于作品编辑页（含版本记录）：切到设置、声音库或作品列表时立即保存未落盘的修改并关闭作品，这些页面退出不再保存作品；内容未变化的保存不再改写状态文件，数据目录不可写时也不会因此挡住退出；删除当前作品后切换到的空白新作品不会在退出时被意外创建。

## [0.0.19] - 2026-10-16

### English

- Validate VOS speech input against V-Scheduler's measured limits before loading models. Direct and gateway calls share text, speed and bounded audio protections, while existing Thor scheduling remains compatible.

### 简体中文

- VOS 语音接口按 V-Scheduler 下发的实测范围校验文字、语速和音频；超限请求在加载模型前拒绝，音频解码有界，直连和网关采用相同保护，并兼容现有 Thor 调度。

## [0.0.18] - 2026-10-16

### English

- Use the unified V-Scheduler application for model management, model routing and scheduling. Preserve shared model files and existing gateway APIs; resolve the dependency from its current published release during packaging.

### 简体中文

- VOS 安装统一依赖 V-Scheduler，模型管理改用其内置服务；保留共享模型文件及原有网关接口，打包时实时核验已发布依赖版本。

## [0.0.16] - 2026-10-15

### English

- Fix VOS sign-in and blank workbench failures, including secure UUID and S256 PKCE support on LAN HTTP.
- Restore dedicated ASR, original TTS, speaker recognition and hotword pages, with model categories under the expandable Model management sidebar.
- Keep settings navigation inside the workbench, add a return link to the compatibility console, restore settings scrolling and share the workbench theme across service pages.
- Manage all creator variants, music models and soundfonts through ModelScope/Model Hub, with per-model download, cancellation and file-verification status; import-only weights never offer a nonexistent download, and cancellation does not stop unrelated models sharing a repository.
- Add multilingual music/score job, cancellation and private-result API documentation, alongside the existing speech APIs and OpenAPI contract.
- Support VOS-authenticated, versioned Scheduler binding and hot reload without bypassing resource admission; keep uncertain execution states and unconfirmed results private.

### 简体中文

- 修复 VOS 登录与工作台白屏问题，支持局域网 HTTP 下的安全 UUID 与 S256 PKCE 登录。
- 补齐 ASR、原有 TTS、声纹与热词专用页面，模型分类移入左侧可展开的“模型管理”子菜单。
- 设置内部切换不再跳出工作台，旧控制台增加返回入口；修复设置页滚动，统一语音服务页面与工作台主题。
- 通过 ModelScope / Model Hub 管理全部创作精度、音乐模型与音色库，显示逐模型下载、停止与文件校验状态；仅导入权重不再提供不存在的下载，取消不再影响同仓库的其他模型。
- 补齐音乐、编曲、任务查询/取消与用户私有结果的多语言 API 文档，并保留原有语音接口和 OpenAPI 契约。
- 增加经 VOS 身份核验的版本化调度绑定与热更新，不绕过资源准入；执行停止未知或调度尚未确认成功时不交付结果。

## [0.0.15] - 2026-10-15

### English

- VOS V-Voice adds a voice-creation workbench while retaining its app identity, icon, complete legacy model catalog, ASR, translation, streaming, hotwords, speaker recognition, TTS and compatible APIs. The retained service console is available alongside the workbench.
- All 38 upstream creative model/precision variants remain supported. Shared weights use ModelScope and Model Hub; native capabilities appear in V-Router discovery. Model-specific licenses apply, and import-only variants still require verified original files.
- Projects and reference voices are isolated by VOS identity. Creation tasks and direct/gateway inference integrate with V-Scheduler, with single-use permit handoff and no duplicate resource reservation. The workbench can follow VOS language without losing an edited draft.
- Migrates the existing six platform profiles, image builds, Feishu records and VOS release pipeline. `UPSTREM` records the original fork source for future merges.
- English, Simplified Chinese and Traditional Chinese UI, with a dedicated multilingual API documentation page covering both standard endpoints and model-specific extensions.
- Model browsing stays responsive during large-weight verification. Only verified models are advertised; generation checks the selected package and honors cancellation before loading it.

### 简体中文

- VOS V-Voice 新增声音创作工作台，保留应用身份、原图标、完整原模型目录、识别、翻译、流式识别、热词、声纹、TTS 与兼容 API；原语音服务控制台继续可用。
- 保留上游全部 38 种创作模型/精度，权重统一经 ModelScope 与 Model Hub 共享管理，并向 V-Router 公开模型原生能力。各模型仍受原始许可约束，仅导入版本仍需提供校验通过的原文件。
- 作品和参考音色按 VOS 身份隔离；创作任务、直接调用和网关推理接入 V-Scheduler，使用单次可核验许可交接，避免重复预约资源。创作界面可跟随 VOS 语言切换且不丢失正在编辑的草稿。
- 迁移原有六个平台 profile、镜像构建、飞书记录和 VOS 发布流程；通过 `UPSTREM` 记录原始 fork 来源，方便后续合并更新。
- 创作界面支持英文、简体中文与繁体中文，新增独立的多语言 API 文档页面，涵盖标准接口和模型专用扩展。
- 大型权重校验期间保持目录浏览可响应；仅公开已验证模型，生成前校验所选模型，并支持在装载前取消。

## [0.2.0] - 2026-10-11

### English

- New Music projects: set the style with tags, write lyrics with section markers or go instrumental, and generate full songs with ACE-Step 1.5 Turbo / XL Turbo or YuE2 3B (vocal songs whose length follows the lyrics; CC BY-NC 4.0, non-commercial). Each take is kept as a version you can preview, compare, reuse and export. Models made of several files can now be downloaded.
- New Score projects: write notes per track by bar and beat, import MIDI, or let an agent compose, then render every track with a General MIDI sound font and mix by role. The track area spans the bottom of the window with sections on the timeline, zoom, scrolling and a playhead; export MIDI or score JSON. Choose MuseScore General, GeneralUser GS or SGM-V2.01. The CLI adds `yovoice score render|midi|from-midi` with stems, MCP adds `render_score`, and the Agent Skill adds a score guide.
- Optional AI providers (DeepSeek, Qwen, Zhipu, Kimi, Doubao, MiniMax, OpenAI, Anthropic, OpenRouter, coding plans, local and custom endpoints) write a whole score or song style, lyrics and title from one sentence, run in the background, and can switch models on the spot.
- A refreshed interface: ticket-style project lists with record and cassette covers, grouped settings, a separate sound font page, side panel toggles in the title bar (the right panel toggle only appears in a workspace), and hover hints only for truncated text or icon buttons.
- The audio.cpp engine is upgraded to v0.9.1 and updates separately from the app; new Windows CUDA 12.4 and 13.3 installers.
- Fixes for long AI requests timing out, saving on exit, Windows time-zone saves, timeline menus, deleting the last project, and clearer error messages and diagnostic logs.

### 简体中文

- 新增“音乐生成”：用标签定风格，写带段落标记的歌词或改为纯音乐，由 ACE-Step 1.5 Turbo / XL Turbo 或 YuE2 3B（带人声、长度随歌词，CC BY-NC 4.0 仅限非商业）生成整首歌曲；每次生成保留为版本，可试听、对比、复用和导出。支持下载由多个文件组成的模型。
- 新增“编曲”：按小节和拍写各声部音符，或导入 MIDI、让 Agent 写谱，用 General MIDI 音色库逐声部渲染并按角色混音。轨道区横跨窗口底部，段落标在时间轴上，可缩放、滚动并显示播放指针；可导出 MIDI 或乐谱 JSON。音色库可选 MuseScore General、GeneralUser GS 或 SGM-V2.01。CLI 新增 `yovoice score render|midi|from-midi`（含分轨），MCP 新增 `render_score`，Agent Skill 新增编曲参考。
- 可选接入 AI 服务（DeepSeek、通义千问、智谱、Kimi、豆包、MiniMax、OpenAI、Anthropic、OpenRouter、编程套餐、本地与自定义接口），一句话写出整份编曲或歌曲的风格、歌词和标题，在后台进行，可随时切换模型。
- 界面焕新：票根式作品列表配唱片与磁带封面，设置页分组，音色库单独成页，左右面板开关集成到标题栏（右侧面板开关只在工作区显示），悬浮提示只在文字被截断或图标按钮需要说明时出现。
- 推理内核升级到 audio.cpp v0.9.1，与应用分开更新；新增 Windows CUDA 12.4 与 13.3 安装包。
- 修复长 AI 请求超时、退出保存、Windows 时区作品保存、时间线菜单、删除最后一个作品等问题，错误提示和诊断日志更具体。

## [0.1.7] - 2026-10-05

### English

- Run a remote speech service with HTTP API and MCP support. Submit, query, cancel, and download generation tasks with authentication, retry deduplication, and configurable timeouts.
- Use the Agent Skill with either a local CLI or a remote service. User guides and CLI packages now include separate English and Chinese documentation.
- Fix Windows save-error reporting and allow a recovery backup when saving on exit fails. Improve diagnostic logs for saving and generation failures.

### 简体中文

- 新增 HTTP API 与 MCP 远程语音服务，支持任务提交、查询、取消和音频下载，提供认证、重试去重与可配置超时。
- Agent Skill 支持本地 CLI 和远程服务；用户指南与 CLI 安装包提供独立中英文文档。
- 修复 Windows 保存错误提示，退出保存失败时可备份作品；完善保存和生成失败的诊断日志。

## [0.1.6] - 2026-10-01

### Added

- 角色支持保存多种演绎方式，每种演绎可独立选择模型和参数，故事台词和语音项目可分别选用。

### Fixed

- 统一演绎选择框与新增、更多按钮的尺寸和对齐。
- 修复音轨面板调高区域遮挡播放按钮的问题，拖拽仅在顶部横线附近触发，横线贴近面板上边线外侧，并缩小播放控制图标。
- 移除应用图标底板边缘的光带，清理透明轮廓杂点，并校准 macOS 图标的主体边界和小尺寸留白。

## [0.1.5] - 2026-09-29

### Added

- 新增故事配音与语音生成两类作品，支持字幕导入、分段生成和可编辑音轨。
- 新增音轨裁剪、撤销与重做、混音及 WAV 导出，支持作品归档导入导出与状态恢复。
- 新增 Kokoro 官方 BF16 模型下载。
- 新增版本变更日志，发布时自动将对应版本的说明展示到 GitHub Release 页面。

### Changed

- 移除待处理台词批量生成，播放时正文始终自动跟随。

### Fixed

- 优化音轨缩放、滚动、片段拖动与磁吸裁剪交互，统一单人和多人播放指针样式。
- 修复旧版 WebKit 下拉浮层样式，通知展示不再挤动工作台布局。
- 改进 Windows 窗口尺寸适配与位置保存，以及 macOS 应用启动和图标边距。

## [0.1.4] - 2026-09-26

### Added

- 新增角色库，保存并复用音色与声音设置；声音库与创作流程共用编辑能力。
- 新增 Kokoro 官方 Q8 模型下载及 49 个内置音色，支持实验性多语言和中文版本导入。

### Changed

- 优化声音库、生成历史、参考音频片段与原文管理，统一搜索、头像、音频试听和弹窗交互。

### Fixed

- 修复 macOS 麦克风权限回调崩溃，兼容旧版 macOS 的下拉选择器。
- 修复 VoxCPM2 长参考音频的编码器容量问题。
- 修复服务退出时未等待清理完成的问题，并保留 Windows 界面兼容修复。

## [0.1.3] - 2026-09-19

### Changed

- 优化 Windows 窗口边框、滚动、原生菜单与应用对话框。
- 新增代理开关和设置自动保存，调整下拉菜单定位。

### Fixed

- 修复 Windows 下载归档目录路径处理，完善 .NET 8 构建兼容性。

## [0.1.2] - 2026-09-18

### Added

- 新增 OmniVoice 与 Qwen3-TTS 模型及对应的声音设计、克隆和生成参数。
- 新增英文界面，支持语言偏好及 macOS 菜单、提示本地化。

### Changed

- 整理偏好设置、模型目录操作与生成控制面板。

### Fixed

- 修复 macOS 自动更新时 `lipo` 架构校验参数顺序错误。

## [0.1.1] - 2026-09-16

### Added

- 新增 VoxCPM2 Q8 / BF16，支持声音设计、音色克隆和参考原文辅助克隆，App 与 CLI 均可使用。
- 新增声音描述、引导强度、推理步数和随机种子设置。

### Changed

- 优化模型管理布局与按钮，下载期间可移除其他模型的登记。
- 简化 `make app-run`，分离日常启动与安装包制作；采用完整生成后播放。

### Fixed

- 修复 macOS 麦克风权限归属，改用原生权限请求。

## [0.1.0] - 2026-09-16

### Added

- 首个公开版本，提供 macOS Apple Silicon 与 Windows 桌面安装包。
- 支持 IndexTTS 2.0 / 2.5 本地生成、模型下载及 GGUF 导入。
- 支持参考音色、参考演绎、情绪调节、文字引导和参考音频录制。
- 提供声音库、作品历史、版本管理与音频试听。
- 提供 macOS、Windows、Linux 独立 CLI 与 Agent Skill，内置精简 FFmpeg 处理常见音频格式。
