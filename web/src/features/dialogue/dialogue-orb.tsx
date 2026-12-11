import { useEffect, useId, useRef, type ReactNode, type RefObject } from 'react';

export type DialoguePersona = 'companion' | 'study' | 'interview';
export type DialogueOrbPhase = 'idle' | 'loading' | 'active' | 'ending' | 'error' | 'unavailable';

// 氛围感有机颗粒渐变球体：参照 ElevenLabs 柔和渐变色板，通过 CSS 变量 --orb-level 响应实时音频能量。
// 仅在通话活跃且页面可见时驱动帧循环，避免静止或后台时持续占用 CPU。
export function DialogueOrb({
  persona,
  phase,
  levelRef,
  muted = false,
  compact = false,
  children,
}: {
  persona: DialoguePersona;
  phase: DialogueOrbPhase;
  levelRef: RefObject<number>;
  muted?: boolean;
  compact?: boolean;
  children?: ReactNode;
}) {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const grainId = useId();

  useEffect(() => {
    const node = rootRef.current;
    if (!node) return;
    if (phase !== 'active') {
      node.style.setProperty('--orb-level', '0');
      return;
    }

    const reduced = typeof window !== 'undefined'
      && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (reduced) {
      node.style.setProperty('--orb-level', '0');
      return;
    }

    let frame = 0;
    let smoothed = 0;

    const tick = () => {
      if (document.hidden) {
        frame = 0;
        return;
      }
      const target = Math.max(0, Math.min(1, levelRef.current ?? 0));
      // 上升快、回落缓，使语音起伏自然不抖动。
      smoothed += (target - smoothed) * (target > smoothed ? 0.28 : 0.12);
      node.style.setProperty('--orb-level', smoothed.toFixed(3));
      frame = window.requestAnimationFrame(tick);
    };

    const onVisibility = () => {
      if (!document.hidden && !frame) frame = window.requestAnimationFrame(tick);
    };

    frame = window.requestAnimationFrame(tick);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      if (frame) window.cancelAnimationFrame(frame);
      node.style.setProperty('--orb-level', '0');
    };
  }, [phase, levelRef]);

  return (
    <div
      ref={rootRef}
      className="dialogue-orb-wrap"
      data-persona={persona}
      data-phase={phase}
      data-muted={muted ? 'true' : 'false'}
      data-compact={compact ? 'true' : 'false'}
    >
      <div className="dialogue-orb-aura" aria-hidden="true" />
      <div className="dialogue-orb-ring" aria-hidden="true" />
      <div className="dialogue-orb-sphere" aria-hidden="true">
        <div className="dialogue-orb-layer dialogue-orb-layer-a" />
        <div className="dialogue-orb-layer dialogue-orb-layer-b" />
        <div className="dialogue-orb-highlight" />
        <svg className="dialogue-orb-grain" viewBox="0 0 100 100" preserveAspectRatio="none">
          <filter id={grainId}>
            <feTurbulence type="fractalNoise" baseFrequency="0.82" numOctaves="3" stitchTiles="stitch" />
            <feColorMatrix type="saturate" values="0" />
          </filter>
          <rect width="100%" height="100%" filter={`url(#${grainId})`} />
        </svg>
      </div>
      {children ? <div className="dialogue-orb-anchor">{children}</div> : null}
    </div>
  );
}

// 底部角色选择器旁的迷你渐变球头像，与主球体角色色调同步。
export function DialogueOrbMini({ persona }: { persona: DialoguePersona }) {
  return (
    <span className="dialogue-orb-mini" data-persona={persona} aria-hidden="true">
      <span className="dialogue-orb-mini-sheen" />
    </span>
  );
}
