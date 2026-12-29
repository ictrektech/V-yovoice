import type { AlignedWord, Transcript, TranscriptCaption } from '../workbench';
import { isDesktop } from './bridge';
import { readLocal, removeLocal, writeLocal } from './local-store';
import { decodeAudio, encodeWavFrames } from './sound';
import { isVos, schedulerFetch, selectWorkbenchNode, vosCall, vosFetch, type WorkbenchNode } from './vos';

// 统一运行时能力边界：页面优先依赖此适配层，减少在业务组件中散落 isVos 判断。
export interface RuntimeCapabilities {
  mode: 'vos' | 'desktop' | 'preview';
  isVos: boolean;
  hasNodeSelection: boolean;
  hasServiceTools: boolean;
  hasCommunityMusic: boolean;
  hasLocalModelImport: boolean;
  hasStemActions: boolean;
  hasCaptionExport: boolean;
  hasDesktopExportFormats: boolean;
  hasBrowserTitlebar: boolean;
}

export const runtimeCapabilities: RuntimeCapabilities = {
  mode: isVos ? 'vos' : isDesktop ? 'desktop' : 'preview',
  isVos,
  hasNodeSelection: isVos,
  hasServiceTools: isVos,
  hasCommunityMusic: !isVos,
  hasLocalModelImport: !isVos,
  hasStemActions: !isVos,
  hasCaptionExport: !isVos,
  hasDesktopExportFormats: isDesktop,
  hasBrowserTitlebar: !isDesktop && !isVos,
};

export type WorkbenchPlacement = WorkbenchNode & {
  node_name?: string | null;
  profile: string;
  model_id: string;
};

export type ComputePreparation = {
  model_id: string;
  state: 'preparing' | 'failed' | 'interrupted' | 'registered';
  phase?: string;
  received_bytes?: number;
  total_bytes?: number;
  error?: string | null;
};

export type ComputeNode = {
  deployment_id: string;
  node_id: string;
  node_name?: string | null;
  profile: string;
  ready_models: string[];
  preparations: ComputePreparation[];
  can_prepare: boolean;
};

export type TranscribePlacement = {
  deployment_id: string;
  executor_id: string;
  node_id: string;
  node_name?: string | null;
  model_id: string;
  profile: string;
};

export type TranscribeModel = {
  key: string;
  name: string;
  kind: string;
  status: string;
};

const workbenchNodeKey = 'vvoice-workbench-node';
const transcribeTargetKey = 'vvoice-transcribe-target';
const transcribeModelKey = 'vvoice-transcribe-model';

export const workbenchChoiceKey = (row: WorkbenchNode) => `${row.deployment_id}:${row.node_id}`;
export const transcribePlacementKey = (row: Pick<TranscribePlacement, 'deployment_id' | 'executor_id'>) =>
  `${row.deployment_id}:${row.executor_id}`;

export function readSavedWorkbenchNode(): WorkbenchPlacement | undefined {
  const raw = readLocal(workbenchNodeKey);
  if (!raw) return undefined;
  try {
    const parsed = JSON.parse(raw) as Partial<WorkbenchPlacement>;
    if (typeof parsed.node_id === 'string' && typeof parsed.deployment_id === 'string') {
      return {
        node_id: parsed.node_id,
        deployment_id: parsed.deployment_id,
        node_name: parsed.node_name ?? null,
        profile: typeof parsed.profile === 'string' ? parsed.profile : '',
        model_id: typeof parsed.model_id === 'string' ? parsed.model_id : '',
      };
    }
  } catch { /* 损坏的本地缓存忽略 */ }
  removeLocal(workbenchNodeKey);
  return undefined;
}

export interface WorkbenchNodeSnapshot {
  selectedNode?: WorkbenchPlacement;
  selectedComputeNode?: ComputeNode;
  placements: WorkbenchPlacement[];
  nodes: ComputeNode[];
  remoteModelIds: ReadonlySet<string> | null;
}

const workbenchNodeListeners = new Set<() => void>();
let workbenchNodeSnapshot: WorkbenchNodeSnapshot = {
  selectedNode: undefined,
  selectedComputeNode: undefined,
  placements: [],
  nodes: [],
  remoteModelIds: null,
};

function computeRemoteModelIds(
  selectedNode: WorkbenchPlacement | undefined,
  placements: WorkbenchPlacement[],
  nodes: ComputeNode[],
): ReadonlySet<string> | null {
  if (!isVos || !selectedNode) return null;
  const ids = new Set<string>();
  for (const row of placements) {
    if (row.deployment_id === selectedNode.deployment_id && row.model_id) {
      ids.add(row.model_id.replace(/^audiocpp-/, ''));
    }
  }
  const matchedNode = nodes.find(row => row.deployment_id === selectedNode.deployment_id);
  if (matchedNode) {
    for (const modelId of matchedNode.ready_models) {
      ids.add(modelId.replace(/^audiocpp-/, ''));
    }
  }
  return ids;
}

function updateWorkbenchNodeSnapshot(
  nextSelected: WorkbenchPlacement | undefined,
  nextPlacements: WorkbenchPlacement[],
  nextNodes: ComputeNode[] = workbenchNodeSnapshot.nodes,
) {
  const selectedComputeNode = nextSelected
    ? nextNodes.find(row => row.deployment_id === nextSelected.deployment_id)
    : undefined;
  workbenchNodeSnapshot = {
    selectedNode: nextSelected,
    selectedComputeNode,
    placements: nextPlacements,
    nodes: nextNodes,
    remoteModelIds: computeRemoteModelIds(nextSelected, nextPlacements, nextNodes),
  };
  workbenchNodeListeners.forEach(listener => listener());
}

export function subscribeWorkbenchNodeState(listener: () => void) {
  workbenchNodeListeners.add(listener);
  return () => { workbenchNodeListeners.delete(listener); };
}

export function getWorkbenchNodeState(): WorkbenchNodeSnapshot {
  return workbenchNodeSnapshot;
}

export function setWorkbenchPlacements(items: WorkbenchPlacement[]) {
  updateWorkbenchNodeSnapshot(workbenchNodeSnapshot.selectedNode, items, workbenchNodeSnapshot.nodes);
}

export function setWorkbenchComputeState(items: WorkbenchPlacement[], nodes: ComputeNode[]) {
  updateWorkbenchNodeSnapshot(workbenchNodeSnapshot.selectedNode, items, nodes);
}

export function saveWorkbenchNode(node: WorkbenchPlacement | undefined) {
  if (node) {
    writeLocal(workbenchNodeKey, JSON.stringify(node));
    selectWorkbenchNode({ node_id: node.node_id, deployment_id: node.deployment_id });
  } else {
    removeLocal(workbenchNodeKey);
    selectWorkbenchNode(undefined);
  }
  updateWorkbenchNodeSnapshot(node, workbenchNodeSnapshot.placements, workbenchNodeSnapshot.nodes);
}

export async function fetchWorkbenchCompute(signal?: AbortSignal): Promise<{
  items: WorkbenchPlacement[];
  nodes: ComputeNode[];
}> {
  const response = await vosFetch('/api/v1/compute/placements?task_type=voice.workbench', { signal });
  if (!response.ok) throw new Error(String(response.status));
  const result = await response.json() as { items?: WorkbenchPlacement[]; nodes?: ComputeNode[] };
  return {
    items: Array.isArray(result.items) ? result.items : [],
    nodes: Array.isArray(result.nodes) ? result.nodes : [],
  };
}

export async function fetchWorkbenchPlacements(signal?: AbortSignal): Promise<WorkbenchPlacement[]> {
  const { items } = await fetchWorkbenchCompute(signal);
  return items;
}

// 在选定的远端算力节点上原地触发模型同步与登记（复用 V-Scheduler 准入流程）。
export async function prepareRemoteModel(deploymentId: string, modelId: string): Promise<ComputePreparation> {
  const response = await vosFetch(`/api/v1/compute/deployments/${encodeURIComponent(deploymentId)}/models`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model_id: modelId, weight_mode: 'auto' }),
  });
  if (!response.ok) {
    let detail = String(response.status);
    try {
      const body = await response.json() as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch { /* 非 JSON 响应沿用状态码 */ }
    throw new Error(detail);
  }
  const record = await response.json() as ComputePreparation;
  // 立即更新前端快照，让模型选择器和「生成语音」主按钮无需等待下次轮询即可进入部署等待态。
  const nextNodes = workbenchNodeSnapshot.nodes.map(node => {
    if (node.deployment_id !== deploymentId) return node;
    const rest = node.preparations.filter(item => item.model_id !== modelId);
    return { ...node, preparations: [...rest, record] };
  });
  updateWorkbenchNodeSnapshot(workbenchNodeSnapshot.selectedNode, workbenchNodeSnapshot.placements, nextNodes);
  return record;
}

export function readSavedTranscribeTarget(): string {
  return readLocal(transcribeTargetKey) || 'local';
}

export function saveTranscribeTarget(value: string) {
  if (!value || value === 'local') removeLocal(transcribeTargetKey);
  else writeLocal(transcribeTargetKey, value);
}

export function readSavedTranscribeModel(): string {
  return readLocal(transcribeModelKey) || '';
}

export function saveTranscribeModel(value: string) {
  if (!value) removeLocal(transcribeModelKey);
  else writeLocal(transcribeModelKey, value);
}

export async function fetchTranscribePlacements(signal?: AbortSignal): Promise<{
  items: TranscribePlacement[];
  nodes: ComputeNode[];
  canForceAdmission: boolean;
}> {
  const response = await schedulerFetch('/api/v1/voice/compute/placements', { signal });
  if (!response.ok) throw new Error(String(response.status));
  const result = await response.json() as {
    items?: TranscribePlacement[];
    nodes?: ComputeNode[];
    can_force_admission?: boolean;
  };
  return {
    items: Array.isArray(result.items) ? result.items : [],
    nodes: Array.isArray(result.nodes) ? result.nodes : [],
    canForceAdmission: Boolean(result.can_force_admission),
  };
}

export async function fetchTranscribeModels(signal?: AbortSignal): Promise<TranscribeModel[]> {
  const response = await vosFetch('/api/v1/models', { signal });
  if (!response.ok) throw new Error(String(response.status));
  const rows = await response.json() as TranscribeModel[];
  return Array.isArray(rows) ? rows.filter(item => item.kind === 'asr' && item.status === 'ready') : [];
}

export async function fetchDialogueSupported(signal?: AbortSignal): Promise<boolean> {
  if (!isVos) return false;
  try {
    const response = await vosFetch('/api/v1/dialogue/status', { signal });
    if (!response.ok) return false;
    const value = await response.json() as { supported?: boolean };
    return Boolean(value?.supported);
  } catch {
    return false;
  }
}

export const mossModel = 'audiocpp-moss-transcribe-diarize-q8';

type RawTranscriptionPayload = {
  text?: string;
  language?: string;
  duration?: number;
  complete?: boolean;
  segments?: Array<{ start?: number; end?: number; text?: string; speaker?: string }>;
  words?: Array<{ word?: string; text?: string; start?: number; end?: number }>;
};

async function readResponseError(response: Response): Promise<string> {
  if (response.status === 415) return '@yovoice.error.unreadableRecording';
  const text = await response.text().catch(() => '');
  if (!text) return `HTTP ${response.status}`;
  const detailText = (value: unknown): string => {
    if (typeof value === 'string' && value.trim()) return value.trim();
    if (value && typeof value === 'object' && 'message' in value && typeof (value as { message: unknown }).message === 'string') {
      return String((value as { message: string }).message).trim();
    }
    return '';
  };
  try {
    const parsed = JSON.parse(text) as { detail?: unknown; message?: unknown; error?: unknown };
    for (const candidate of [parsed.detail, parsed.message, parsed.error]) {
      const message = detailText(candidate);
      if (message) return message;
    }
  } catch { /* 非 JSON 错误体直接截取文本 */ }
  return text.slice(0, 300);
}

async function parseTranscriptionResponse(response: Response): Promise<RawTranscriptionPayload> {
  if (!response.ok) throw new Error(await readResponseError(response));
  const completeHeader = response.headers.get('X-VVoice-Transcription-Complete');
  const raw = await response.json() as RawTranscriptionPayload & { detail?: unknown };
  if (completeHeader === 'false' || raw.complete === false) {
    throw new Error(typeof raw.detail === 'string' && raw.detail.trim() ? raw.detail.trim() : '@yovoice.error.unknown');
  }
  return raw;
}

function normalizeTranscription(raw: RawTranscriptionPayload): {
  text: string;
  language: string;
  duration: number;
  words: AlignedWord[];
  captions: TranscriptCaption[];
} {
  const text = typeof raw.text === 'string' ? raw.text.trim() : '';
  const language = typeof raw.language === 'string' ? raw.language : '';
  const words: AlignedWord[] = Array.isArray(raw.words)
    ? raw.words
      .filter(item => typeof (item.word ?? item.text) === 'string')
      .map(item => ({
        word: String(item.word ?? item.text ?? ''),
        start: Number(item.start) || 0,
        end: Number(item.end) || 0,
      }))
    : [];
  let captions: TranscriptCaption[] = Array.isArray(raw.segments)
    ? raw.segments
      .map(seg => ({
        start: Number(seg.start) || 0,
        end: Number(seg.end) || 0,
        text: typeof seg.text === 'string' ? seg.text.trim() : '',
        ...(seg.speaker ? { speaker: seg.speaker } : {}),
      }))
      .filter(seg => seg.text.length > 0)
    : [];
  const lastCaptionEnd = captions.length ? captions[captions.length - 1].end : 0;
  const lastWordEnd = words.length ? words[words.length - 1].end : 0;
  const duration = Number(raw.duration) || Math.max(lastCaptionEnd, lastWordEnd, 0);
  if (!captions.length && text) {
    captions = [{ start: 0, end: duration, text }];
  }
  return { text, language, duration, words, captions };
}

function fileExtension(name: string): string {
  const match = /\.([a-zA-Z0-9]{1,8})$/.exec(name);
  return match ? `.${match[1].toLowerCase()}` : '.wav';
}

type ModelInputLimits = {
  limits: { duration_seconds: number; input_bytes: number; sample_rate: number } | null;
  max_upload_bytes?: number;
};

async function fetchModelInputLimits(model: string, signal: AbortSignal): Promise<ModelInputLimits> {
  try {
    const response = await vosFetch(`/api/v1/models/${encodeURIComponent(model)}/input-limits`, { signal });
    if (!response.ok) return { limits: null };
    return await response.json() as ModelInputLimits;
  } catch {
    return { limits: null };
  }
}

function joinTranscriptText(parts: string[]): string {
  return parts.filter(Boolean).reduce((text, part) => {
    // 中日韩文字直接相接；英文等单词之间保留空格。
    const separator = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}\p{Punctuation}]$/u.test(text)
      && /^[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u.test(part) ? '' : ' ';
    return text ? text + separator + part : part;
  }, '');
}

async function transcribePrimaryFile(file: File, model: string, signal: AbortSignal, maxMinutes: number): Promise<RawTranscriptionPayload> {
  const { limits, max_upload_bytes: maxUploadBytes } = await fetchModelInputLimits(model, signal);
  signal.throwIfAborted();

  if (limits) {
    const rate = 16000;
    const maximum = maxUploadBytes && maxUploadBytes > 0 ? maxUploadBytes : limits.input_bytes;
    const frames = Math.floor(Math.min(limits.duration_seconds * rate, (Math.min(limits.input_bytes, maximum) - 44) / 2));
    if (Number.isFinite(frames) && frames > 0 && limits.sample_rate >= rate) {
      const audio = await decodeAudio(file, rate).catch(() => null);
      signal.throwIfAborted();
      if (audio && audio.length > 0) {
        if (model === mossModel && audio.duration > maxMinutes * 60) throw new Error('@yovoice.error.transcribeDuration');
        let nextSpeaker = 1;
        const textParts: string[] = [];
        const mergedSegments: TranscriptCaption[] = [];
        const mergedWords: Array<{ word: string; start: number; end: number }> = [];
        let language = '';
        for (let offset = 0; offset < audio.length; offset += frames) {
          signal.throwIfAborted();
          const end = Math.min(audio.length, offset + frames);
          const offsetSeconds = offset / rate;
          const chunkDuration = (end - offset) / rate;
          const form = new FormData();
          form.append('file', encodeWavFrames(audio, offset, end), 'segment.wav');
          form.append('model', model);
          form.append('response_format', 'verbose_json');
          const response = await vosFetch('/v1/audio/transcriptions', { method: 'POST', body: form, signal });
          const part = await parseTranscriptionResponse(response);
          const partText = typeof part.text === 'string' ? part.text.trim() : '';
          if (partText) textParts.push(partText);
          if (!language && typeof part.language === 'string') language = part.language;
          if (Array.isArray(part.segments) && part.segments.length > 0) {
            const labels = new Map<string, string>();
            const partLength = Number(part.duration) > 0 ? Number(part.duration) : chunkDuration;
            for (const seg of part.segments) {
              if (seg.speaker && !labels.has(seg.speaker)) labels.set(seg.speaker, 'S' + String(nextSpeaker++).padStart(2, '0'));
              const segText = typeof seg.text === 'string' ? seg.text.trim() : '';
              if (!segText) continue;
              mergedSegments.push({
                start: offsetSeconds + (Number(seg.start) || 0),
                end: offsetSeconds + (Number(seg.end) > 0 ? Number(seg.end) : partLength),
                text: segText,
                ...(seg.speaker ? { speaker: labels.get(seg.speaker) } : {}),
              });
            }
          } else if (partText) {
            mergedSegments.push({ start: offsetSeconds, end: offsetSeconds + chunkDuration, text: partText });
          }
          if (Array.isArray(part.words)) {
            for (const item of part.words) {
              const word = String(item.word ?? item.text ?? '');
              if (!word) continue;
              mergedWords.push({
                word,
                start: offsetSeconds + (Number(item.start) || 0),
                end: offsetSeconds + (Number(item.end) || 0),
              });
            }
          }
        }
        return {
          text: joinTranscriptText(textParts),
          language,
          duration: audio.duration,
          segments: mergedSegments,
          words: mergedWords,
        };
      }
      // 浏览器无法解码容器格式时回退到服务端整文件分段端点。
      const fullForm = new FormData();
      fullForm.append('file', file, file.name);
      fullForm.append('model', model);
      fullForm.append('response_format', 'verbose_json');
      const fullResponse = await vosFetch('/v1/audio/transcriptions/full', { method: 'POST', body: fullForm, signal });
      return await parseTranscriptionResponse(fullResponse);
    }
  }

  const form = new FormData();
  form.append('file', file, file.name);
  form.append('model', model);
  form.append('response_format', 'verbose_json');
  const response = await vosFetch('/v1/audio/transcriptions', { method: 'POST', body: form, signal });
  return await parseTranscriptionResponse(response);
}

export async function transcribeOnVos(
  file: File,
  options: { model?: string; placement?: TranscribePlacement; forceAdmission?: boolean; maxMinutes?: number },
  signal: AbortSignal,
): Promise<{ transcript: Transcript; actualNode?: string }> {
  let raw: RawTranscriptionPayload;
  let actualNode: string | undefined;

  if (options.placement) {
    const form = new FormData();
    form.append('file', file, file.name);
    form.append('deployment_id', options.placement.deployment_id);
    form.append('executor_id', options.placement.executor_id);
    if (options.forceAdmission) form.append('force_admission', 'true');
    const response = await schedulerFetch('/api/v1/voice/compute/transcriptions', { method: 'POST', body: form, signal });
    if (!response.ok) throw new Error(await readResponseError(response));
    const receipt = await response.json() as {
      deployment_id?: string;
      executor_id?: string;
      node_id?: string;
      transcription?: RawTranscriptionPayload;
    };
    if (
      (receipt.deployment_id && receipt.deployment_id !== options.placement.deployment_id)
      || (receipt.executor_id && receipt.executor_id !== options.placement.executor_id)
      || (receipt.node_id && receipt.node_id !== options.placement.node_id)
    ) {
      throw new Error('@yovoice.remoteVoice.placementMismatch');
    }
    actualNode = receipt.node_id || options.placement.node_name || options.placement.node_id;
    raw = receipt.transcription ?? {};
  } else {
    if (!options.model) throw new Error('ASR model is required');
    raw = await transcribePrimaryFile(file, options.model, signal, options.maxMinutes ?? 60);
  }

  signal.throwIfAborted();
  const normalized = normalizeTranscription(raw);
  if (!normalized.text && !normalized.captions.length) throw new Error('@yovoice.error.transcribeEmpty');
  if (!options.placement && options.model === mossModel && normalized.duration > (options.maxMinutes ?? 60) * 60) {
    throw new Error('@yovoice.error.transcribeDuration');
  }
  const name = file.name.replace(/\.[^.]+$/, '').slice(0, 120);

  const transcript = await vosCall<Transcript>('transcript.create', {
    name,
    text: normalized.text,
    language: normalized.language,
    duration: normalized.duration,
    words: normalized.words,
    captions: normalized.captions,
  });
  try {
    return { transcript: await attachRecording(transcript.id, file, false, signal), actualNode };
  } catch {
    // 先保留转写结果，编辑页提供补充录音操作。
    return { transcript, actualNode };
  }
}

export async function attachRecording(id: string, file: File, restore = true, signal?: AbortSignal): Promise<Transcript> {
  const params = new URLSearchParams({ id, ext: fileExtension(file.name), restore: restore ? '1' : '0' });
  const response = await vosFetch('/studio-api/transcript-media?' + params, { method: 'POST', body: file, signal });
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}
