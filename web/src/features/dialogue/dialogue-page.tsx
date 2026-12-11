import { useEffect, useRef, useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl';
import { useTranslator } from '@astryxdesign/core/i18n';
import { Mic, MicOff, Phone, PhoneOff } from 'lucide-react';
import { Selector } from '../../shared/selector';
import { useElapsed } from '../../shared/lib/use-elapsed';
import { isVos, vosBase, vosFetch } from '../../shared/lib/vos';
import { DialogueOrb, DialogueOrbMini, type DialogueOrbPhase, type DialoguePersona } from './dialogue-orb';
import { inspectMicrophone, microphoneError, type MicrophoneState } from './microphone';

type Status = {
  supported: boolean;
  model_installed: boolean;
  state: string;
  busy: boolean;
  idle_unload_seconds: number;
};

type Phase = 'idle' | 'loading' | 'active' | 'ending' | 'error';
type ViewMode = 'voice' | 'transcript';

const languages = [
  { value: 'zh', label: '中文' },
  { value: 'en', label: 'EN' },
];

function downsample(input: Float32Array, inputRate: number, outputRate = 24000): Int16Array {
  if (inputRate === outputRate) {
    const exact = new Int16Array(input.length);
    for (let i = 0; i < input.length; i++) exact[i] = Math.max(-32768, Math.min(32767, Math.round(input[i] * 32767)));
    return exact;
  }
  const length = Math.max(1, Math.round(input.length * outputRate / inputRate));
  const output = new Int16Array(length);
  const ratio = inputRate / outputRate;
  for (let i = 0; i < length; i++) {
    const position = i * ratio;
    const left = Math.floor(position);
    const right = Math.min(input.length - 1, left + 1);
    const value = input[left] + (input[right] - input[left]) * (position - left);
    output[i] = Math.max(-32768, Math.min(32767, Math.round(value * 32767)));
  }
  return output;
}

function computeFloatRms(samples: Float32Array): number {
  if (!samples.length) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i += 4) {
    const v = samples[i];
    sum += v * v;
  }
  const rms = Math.sqrt(sum / Math.ceil(samples.length / 4));
  return Math.min(1, rms * 6.5);
}

function computePcm16Rms(samples: Int16Array): number {
  if (!samples.length) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i += 4) {
    const v = samples[i] / 32768;
    sum += v * v;
  }
  const rms = Math.sqrt(sum / Math.ceil(samples.length / 4));
  return Math.min(1, rms * 5.5);
}

function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function DialoguePage() {
  const t = useTranslator();
  const personas: { value: DialoguePersona; label: string }[] = [
    { value: 'companion', label: t('@vvoice.dialogue.personaCompanion') },
    { value: 'study', label: t('@vvoice.dialogue.personaStudy') },
    { value: 'interview', label: t('@vvoice.dialogue.personaInterview') },
  ];
  const [status, setStatus] = useState<Status | null>(null);
  const [phase, setPhase] = useState<Phase>('idle');
  const [language, setLanguage] = useState('zh');
  const [persona, setPersona] = useState<DialoguePersona>('companion');
  const [viewMode, setViewMode] = useState<ViewMode>('voice');
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState('');
  const [text, setText] = useState('');
  const [microphone, setMicrophone] = useState<MicrophoneState>('checking');

  const socket = useRef<WebSocket | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const micContext = useRef<AudioContext | null>(null);
  const playbackContext = useRef<AudioContext | null>(null);
  const playAt = useRef(0);
  const microphoneFailed = useRef(false);
  const sendAudio = useRef(false);
  const mutedRef = useRef(false);
  const micLevelRef = useRef(0);
  const playbackLevelRef = useRef(0);
  const playbackUntilRef = useRef(0);
  const audioLevelRef = useRef(0);
  const transcriptRef = useRef<HTMLDivElement | null>(null);

  const active = phase === 'active' || phase === 'ending';
  const busy = active || phase === 'loading';
  const elapsed = useElapsed(phase === 'active');

  async function refresh() {
    try {
      const response = await vosFetch('/api/v1/dialogue/status');
      if (!response.ok) throw new Error(await response.text());
      setStatus(await response.json());
    } catch (value) {
      setError(String(value));
    }
  }

  useEffect(() => {
    if (isVos) void refresh();
    const detect = () => { void inspectMicrophone().then(setMicrophone); };
    detect();
    const media = navigator.mediaDevices;
    media?.addEventListener?.('devicechange', detect);
    window.addEventListener('focus', detect);
    return () => {
      media?.removeEventListener?.('devicechange', detect);
      window.removeEventListener('focus', detect);
      socket.current?.close();
      socket.current = null;
      stopAudio();
    };
  }, []);

  useEffect(() => {
    mutedRef.current = muted;
    if (muted) {
      micLevelRef.current = 0;
      const now = performance.now();
      audioLevelRef.current = now < playbackUntilRef.current ? playbackLevelRef.current : 0;
    }
  }, [muted]);

  useEffect(() => {
    if (viewMode !== 'transcript' || !transcriptRef.current) return;
    transcriptRef.current.scrollTop = transcriptRef.current.scrollHeight;
  }, [text, viewMode]);

  function updateCombinedLevel() {
    const now = performance.now();
    const out = now < playbackUntilRef.current ? playbackLevelRef.current : 0;
    audioLevelRef.current = Math.max(mutedRef.current ? 0 : micLevelRef.current, out);
  }

  function stopAudio() {
    sendAudio.current = false;
    mutedRef.current = false;
    setMuted(false);
    micLevelRef.current = 0;
    playbackLevelRef.current = 0;
    playbackUntilRef.current = 0;
    audioLevelRef.current = 0;
    stream.current?.getTracks().forEach(track => track.stop());
    stream.current = null;
    void micContext.current?.close();
    micContext.current = null;
    void playbackContext.current?.close();
    playbackContext.current = null;
    playAt.current = 0;
  }

  function playPcm(raw: ArrayBuffer) {
    const samples = new Int16Array(raw);
    if (!samples.length) return;
    playbackLevelRef.current = computePcm16Rms(samples);
    const chunkMs = (samples.length / 24000) * 1000;
    playbackUntilRef.current = Math.max(playbackUntilRef.current, performance.now()) + chunkMs + 120;
    updateCombinedLevel();

    const context = playbackContext.current ?? new AudioContext({ sampleRate: 24000 });
    playbackContext.current = context;
    const buffer = context.createBuffer(1, samples.length, 24000);
    const channel = buffer.getChannelData(0);
    for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768;
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    const at = Math.max(context.currentTime, playAt.current);
    source.start(at);
    playAt.current = at + buffer.duration;
  }

  async function startMicrophone() {
    const media = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    let context: AudioContext | null = null;
    try {
      context = new AudioContext();
      await context.resume();
      const source = context.createMediaStreamSource(media);
      const processor = context.createScriptProcessor(4096, 1, 1);
      const silent = context.createGain();
      silent.gain.value = 0;
      processor.onaudioprocess = event => {
        if (!sendAudio.current || socket.current?.readyState !== WebSocket.OPEN) return;
        if (mutedRef.current) {
          micLevelRef.current = 0;
          updateCombinedLevel();
          return;
        }
        const channel = event.inputBuffer.getChannelData(0);
        micLevelRef.current = computeFloatRms(channel);
        updateCombinedLevel();
        const pcm = downsample(channel, context!.sampleRate);
        socket.current.send(pcm.buffer);
      };
      source.connect(processor);
      processor.connect(silent);
      silent.connect(context.destination);
      stream.current = media;
      micContext.current = context;
    } catch (value) {
      media.getTracks().forEach(track => track.stop());
      void context?.close();
      throw value;
    }
  }

  async function start() {
    if (!isVos || busy) return;
    setError('');
    setText('');
    setMuted(false);
    mutedRef.current = false;
    microphoneFailed.current = false;
    setPhase('loading');
    stopAudio();
    try {
      await startMicrophone();
    } catch (value) {
      microphoneFailed.current = true;
      setError(microphoneError(t, value));
      setPhase('error');
      stopAudio();
      return;
    }
    try {
      const ticketResponse = await vosFetch('/api/v1/dialogue/tickets', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ language, persona_id: persona, max_seconds: 180 }),
      });
      if (!ticketResponse.ok) throw new Error(await ticketResponse.text());
      const ticket = await ticketResponse.json();
      const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
      const ws = new WebSocket(`${scheme}://${location.host}${vosBase}${ticket.ws_path}?ticket=${encodeURIComponent(ticket.ticket)}`);
      ws.binaryType = 'arraybuffer';
      socket.current = ws;
      ws.onopen = () => ws.send(JSON.stringify({ type: 'start', protocol: 1 }));
      ws.onmessage = event => {
        if (typeof event.data !== 'string') {
          playPcm(event.data);
          return;
        }
        const message = JSON.parse(event.data);
        if (message.type === 'started') {
          setPhase('active');
          sendAudio.current = true;
        } else if (message.type === 'text') {
          setText(current => `${current}${message.text}`.slice(-4000));
        } else if (message.type === 'end') {
          setPhase(microphoneFailed.current ? 'error' : 'idle');
          stopAudio();
          void refresh();
        } else if (message.type === 'error') {
          setError(message.message || message.code || 'Dialogue failed');
          setPhase('error');
          stopAudio();
          void refresh();
        }
      };
      ws.onerror = () => {
        setError(t('@vvoice.dialogue.connectionFailed'));
        setPhase('error');
        stopAudio();
      };
      ws.onclose = () => {
        socket.current = null;
        stopAudio();
        setPhase(current => current === 'error' ? current : 'idle');
      };
    } catch (value) {
      setError(String(value));
      setPhase('error');
      stopAudio();
    }
  }

  async function hangUp() {
    if (!socket.current || socket.current.readyState !== WebSocket.OPEN) return;
    setPhase(current => current === 'error' ? current : 'ending');
    sendAudio.current = false;
    micLevelRef.current = 0;
    audioLevelRef.current = 0;
    stream.current?.getTracks().forEach(track => track.stop());
    stream.current = null;
    socket.current.send(JSON.stringify({ type: 'hang_up' }));
  }

  const unavailable = !isVos || microphone !== 'available' || !status?.supported || !status?.model_installed;
  const stateMessage = status?.busy && !active
    ? t('@vvoice.dialogue.busy')
    : !status?.model_installed
      ? t('@vvoice.dialogue.modelMissing')
      : !status?.supported
        ? t('@vvoice.dialogue.unsupported')
        : microphone === 'missing'
          ? t('@yovoice.error.micNotFound')
          : microphone === 'unsupported'
            ? t('@yovoice.error.micDeniedBrowser')
            : phase === 'loading'
              ? t('@vvoice.dialogue.loading')
              : phase === 'ending'
                ? t('@vvoice.dialogue.ending')
                : phase === 'active'
                  ? (muted ? t('@vvoice.dialogue.muted') : t('@vvoice.dialogue.listening'))
                  : t('@vvoice.dialogue.ready');

  const orbPhase: DialogueOrbPhase = error
    ? 'error'
    : unavailable
      ? 'unavailable'
      : phase;

  const statusTone = error
    ? 'error'
    : phase === 'active'
      ? (muted ? 'muted' : 'active')
      : phase === 'loading' || phase === 'ending'
        ? 'loading'
        : unavailable
          ? 'warn'
          : 'ready';

  const latestCaption = text.length > 160 ? `…${text.slice(-160)}` : text;

  const callControls = (
    <HStack className="dialogue-call-controls" gap={2} vAlign="center" hAlign="center">
      {active ? (
        <>
          <Button
            className="dialogue-mute-btn"
            data-testid="dialogue-mute"
            label={muted ? t('@vvoice.dialogue.unmute') : t('@vvoice.dialogue.mute')}
            tooltip={muted ? t('@vvoice.dialogue.unmute') : t('@vvoice.dialogue.mute')}
            isIconOnly
            variant="secondary"
            icon={muted ? <MicOff size={18} /> : <Mic size={18} />}
            aria-pressed={muted}
            isDisabled={phase === 'ending'}
            onClick={() => setMuted(current => !current)}
          />
          <Button
            className="dialogue-call-btn"
            data-testid="dialogue-hangup"
            data-state="hangup"
            label={t('@vvoice.dialogue.hangup')}
            tooltip={t('@vvoice.dialogue.hangup')}
            isIconOnly
            variant="destructive"
            icon={<PhoneOff size={20} />}
            isDisabled={phase === 'ending'}
            onClick={() => void hangUp()}
          />
        </>
      ) : (
        <Button
          className="dialogue-call-btn"
          data-testid="dialogue-start"
          data-state={phase === 'loading' ? 'loading' : 'idle'}
          label={t('@vvoice.dialogue.start')}
          tooltip={t('@vvoice.dialogue.start')}
          isIconOnly
          variant="primary"
          icon={<Phone size={20} />}
          isLoading={phase === 'loading'}
          isDisabled={unavailable || busy}
          onClick={() => void start()}
        />
      )}
    </HStack>
  );

  return (
    <VStack className="dialogue-page" gap={0}>
      <VStack className="dialogue-stage" gap={0}>
        {/* 顶部极简眉栏：轻量标题与单行状态胶囊 */}
        <HStack className="dialogue-header" hAlign="between" vAlign="center" gap={3} wrap="wrap">
          <VStack className="dialogue-title-group" gap={0}>
            <h1 className="dialogue-title">{t('@vvoice.dialogue.title')}</h1>
            <p className="dialogue-subtitle">{t('@vvoice.dialogue.description')}</p>
          </VStack>
          <HStack
            className="dialogue-status-pill"
            data-tone={statusTone}
            gap={2}
            vAlign="center"
            role={error ? 'alert' : 'status'}
          >
            <span className="dialogue-status-dot" aria-hidden="true" />
            <span className="dialogue-status-text">{error || stateMessage}</span>
          </HStack>
        </HStack>

        {/* 中央交互舞台：语音聚焦模式或编辑感字幕阅读模式 */}
        {viewMode === 'voice' ? (
          <VStack className="dialogue-hero" gap={6} vAlign="center" hAlign="center">
            <DialogueOrb
              persona={persona}
              phase={orbPhase}
              levelRef={audioLevelRef}
              muted={muted}
            >
              {callControls}
            </DialogueOrb>
            <VStack className="dialogue-caption-area" gap={1} hAlign="center">
              {latestCaption ? (
                <p className="dialogue-caption-live" aria-live="polite">{latestCaption}</p>
              ) : (
                <p className="dialogue-hint">{t('@vvoice.dialogue.hint')}</p>
              )}
            </VStack>
          </VStack>
        ) : (
          <VStack className="dialogue-transcript-stage" gap={4}>
            <HStack className="dialogue-transcript-bar" hAlign="between" vAlign="center" gap={3} wrap="wrap">
              <HStack gap={3} vAlign="center">
                <DialogueOrb
                  persona={persona}
                  phase={orbPhase}
                  levelRef={audioLevelRef}
                  muted={muted}
                  compact
                />
                <VStack gap={0}>
                  <span className="dialogue-transcript-persona">
                    {personas.find(item => item.value === persona)?.label}
                  </span>
                  <span className="dialogue-transcript-meta">{error || stateMessage}</span>
                </VStack>
              </HStack>
              {callControls}
            </HStack>
            <div ref={transcriptRef} className="dialogue-transcript-body">
              {text ? (
                <p className="dialogue-transcript" aria-live="polite">{text}</p>
              ) : (
                <p className="dialogue-hint">{t('@vvoice.dialogue.hint')}</p>
              )}
            </div>
          </VStack>
        )}

        {/* 底部悬浮控制栏：左角色选择 · 中语音/字幕切换 · 右语言与通话计时 */}
        <HStack className="dialogue-dock" hAlign="between" vAlign="center" gap={3} wrap="wrap">
          <HStack className="dialogue-dock-persona" gap={2} vAlign="center">
            <DialogueOrbMini persona={persona} />
            <Selector
              className="dialogue-persona-select"
              label={t('@vvoice.dialogue.persona')}
              isLabelHidden
              size="sm"
              variant="ghost"
              value={persona}
              options={personas}
              onChange={value => setPersona(value as DialoguePersona)}
              isDisabled={busy}
            />
          </HStack>

          <div className="dialogue-dock-mode">
            <SegmentedControl
              className="dialogue-pill-segment"
              size="sm"
              label={t('@vvoice.dialogue.title')}
              value={viewMode}
              onChange={value => setViewMode(value as ViewMode)}
            >
              <SegmentedControlItem value="voice" label={t('@vvoice.dialogue.viewVoice')} />
              <SegmentedControlItem value="transcript" label={t('@vvoice.dialogue.viewTranscript')} />
            </SegmentedControl>
          </div>

          <HStack className="dialogue-dock-right" gap={2} vAlign="center">
            {phase === 'active' ? (
              <span className="dialogue-timer time" aria-live="off">{formatDuration(elapsed)}</span>
            ) : null}
            <div className="dialogue-dock-lang">
              <SegmentedControl
                className="dialogue-pill-segment"
                size="sm"
                label={t('@vvoice.dialogue.language')}
                value={language}
                onChange={setLanguage}
              >
                {languages.map(item => (
                  <SegmentedControlItem
                    key={item.value}
                    value={item.value}
                    label={item.label}
                    isDisabled={busy}
                  />
                ))}
              </SegmentedControl>
            </div>
          </HStack>
        </HStack>
      </VStack>
    </VStack>
  );
}
