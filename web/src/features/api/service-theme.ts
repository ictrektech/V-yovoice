import type { CSSProperties, SyntheticEvent } from 'react';

export const serviceFrameStyle: CSSProperties = {
  width: '100%', flex: 1, minHeight: 0, border: 0, visibility: 'hidden',
};

// 同源兼容页复用工作台主题令牌，保留既有表单及接口行为。
export function applyServiceTheme(event: SyntheticEvent<HTMLIFrameElement>) {
  const frame = event.currentTarget;
  const root = frame.contentDocument?.documentElement;
  if (root) {
    const theme = getComputedStyle(document.documentElement);
    for (let index = 0; index < theme.length; index++) {
      const name = theme[index];
      if (/^--(color-|spacing-|radius-|font-|border-|app-)/.test(name)) root.style.setProperty(name, theme.getPropertyValue(name));
    }
    if (theme.colorScheme) root.style.colorScheme = theme.colorScheme;
    root.dataset.workbenchTheme = 'true';
  }
  frame.style.visibility = 'visible';
}
