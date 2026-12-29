import { useEffect, useMemo, useState } from 'react';
import { isVos } from './vos';

export type SharedModelStatus = { status: string; downloaded_bytes?: number; total_bytes?: number; error?: string; task?: { id?: string; phase: string; progress: number; error: string } | null };
type InventoryRow = SharedModelStatus & { key: string };

// VOS 的共享模型由 Model Hub 下载，本地状态没有下载活动；进度只能从服务端目录拉取。
export function useSharedModelInventory(active: boolean, revision = 0) {
  const { rows, failed } = useModelInventory<InventoryRow>('creative-models', active, revision);
  const models = useMemo(() => Object.fromEntries(rows.map(row => [row.key.replace(/^audiocpp-/, ''), row])), [rows]);
  return { models, failed };
}

export function useModelInventory<T>(directory: 'models' | 'creative-models', active: boolean, revision = 0) {
  const [rows, setRows] = useState<T[]>([]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!isVos || !active) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let running = false;
    async function update() {
      if (running) return;
      running = true;
      try {
        const response = await fetch('./api/v1/' + directory, { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error('Shared inventory unavailable');
        const data = await response.json();
        if (!Array.isArray(data)) throw new Error('Invalid model inventory');
        if (!controller.signal.aborted) { setRows(data); setFailed(false); }
      } catch { if (!controller.signal.aborted) setFailed(true); }
      finally { running = false; if (!controller.signal.aborted) timer = setTimeout(() => void update(), 3000); }
    }
    void update();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [active, directory, revision]);
  return { rows, failed };
}
