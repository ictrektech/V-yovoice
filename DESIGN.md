# V-yovoice 设计规范（VOS API 文档精修）

## 1. 设计目标与适用范围

- **设计目标**：消除 VOS 工作台内嵌「API 文档」页面的视觉割裂（贴边页头、重复语言栏、卡片套娃、白底亮青色代码字、深蓝复制按钮残留），使其完全融入主工作台的 Astryx 纸白/墨黑语言。
- **适用页面**：
  - 宿主容器：`web/src/features/api/api-documentation.tsx`
  - 主题注入桥：`web/src/features/api/service-theme.ts`
  - 兼容服务文档样式覆盖：`frontend/src/workbench-theme.css`
- **选定来源**：沿用本项目既有 **Astryx Design System** 令牌与「纸白桌面上的白纸卡片」视觉体系（参考 `web/src/app/base.css`、`web/src/app/shell.css`）。
- **保留项**：
  - 保留同源 `iframe` 复用 `frontend/` 完整多语言 API 文档内容与 9 章节信息结构，不重复维护文档正文。
  - 保留工作台主题切换（`paper` / `ink` 等）自动同步机制。
- **禁用方向**：
  - 禁止在浅色工作台内残留旧深色控制台硬编码色（如 `#070b14`、`#151e30`、`#72dfef`、`#2d469f`）。
  - 禁止出现“宿主标题 + iframe 内部语言栏 + `.api-guide` 外框”三层嵌套。
  - 禁止在工作台内嵌场景使用高饱和霓虹色或独立品牌色覆盖 `--color-accent`。

## 2. 令牌映射（沿用 / 修改 / 新增）

| 用途 | 项目令牌 / 值 | 变更类型 | 说明 |
| --- | --- | --- | --- |
| 工作台纸面底色 | `var(--app-paper)` (`var(--color-background-body)`) | 沿用 | 侧栏、地址卡片、表头、代码块底色 |
| 内容主白纸底色 | `var(--app-white)` (`var(--color-background-surface)`) | 沿用 | `.app-sheet` 与文档主内容背景 |
| 柔和交互面 | `var(--app-surface)` | 沿用 | 行内代码背景、按钮悬浮态 |
| 主文字 | `var(--app-ink)` (`var(--color-text-primary)`) | 沿用 | 标题、正文、路径、行内代码与代码块文字 |
| 次要说明文字 | `var(--app-muted)` (`var(--color-text-secondary)`) | 沿用 | 副标题、表头、参数说明、端点中文名 |
| 细分割线 / 边框 | `var(--app-line)` | 沿用 | 表格边框、端点卡片边框、Tab 下划线 |
| 强调色 / 焦点环 | `var(--color-accent)` / `var(--app-wave)` | 沿用 | 激活 Tab 下划线、链接、键盘焦点环 |
| 字体族 | `var(--app-font)` / `var(--app-mono)` | 沿用 | 正文用无衬线，路径/参数/示例用等宽字体 |
| 字号层级 | `h1: var(--font-size-2xl)`；`h2: var(--font-size-lg)`；正文 `var(--app-ui-font)`；辅助/表格 `var(--app-small-font)` | 修改 | 根节点保持 16px，仅在 `body` 应用 14px 正文，避免内嵌页的 `rem` 令牌按 14px 再次缩小 |
| 间距与圆角 | 页内留白 `var(--spacing-5) var(--spacing-10) var(--spacing-10)`；卡片圆角 `var(--radius-container)`；控件圆角 `var(--radius-element)` | 修改 | 宿主 `<header>` 与 iframe 内 `main` 统一对齐工作台边距，去掉 `.api-guide` 重复外框 |
| 主题极性 | 继承宿主 `color-scheme`（同步 `data-theme` 或计算 `color-scheme`） | 修改 | 取消 `workbench-theme.css` 硬编码 `color-scheme: light`，兼容暗色主题 |
| HTTP Method 语义色 | 基于工作台 `--color-info` / `--color-success` / `--color-warning` / `--color-error`（或 `color-mix` 低饱和底色 + 高对比前景色） | 新增 | 恢复 `GET` / `POST` / `PATCH` / `DELETE` 语义区分，替代统一灰底 |

## 3. 页面布局与组件规范（API 文档页）

### 3.1 布局与响应式
- **单层壳**：嵌入工作台（`html[data-workbench-theme]`）时隐藏 iframe 内部 `<header>`（不再显示重复语言选择栏，语言由工作台统一传入 `locale`），移除 `.api-guide` 外层边框与重复内边距。
- **宽屏内容宽度**：宿主头部与 iframe 内 `main` 均使用 `max-width: calc(var(--spacing-10) * 36)`，桌面端水平内边距 `var(--spacing-10)`，宽 ≤ `900px` 收缩为 `var(--spacing-6)`，≤ `600px` 为 `var(--spacing-5)`；API 表格在宽屏下不再被压缩在窄列内。
- **服务地址条（`.api-addresses`）**：桌面端 3 列网格（宿主机 / 容器网络 / 鉴权），窄屏（≤ `768px`）自动折为单列；使用 `--app-paper` 底色 + `1px solid var(--app-line)`。

### 3.2 关键组件与状态
- **章节导航（`.api-tabs`）**：改为底边线 Tab（对齐 Astryx `TabList` 视觉）：默认透明底 `--app-muted` 文字，悬浮转 `--app-ink`，激活项粗体 `--app-ink` + `2px solid var(--color-accent)` 底线；支持横向平滑滚动，不出现重框胶囊套娃。
- **端点卡片（`.endpoint`）**：白底 `--app-white` + `1px solid var(--app-line)` + `var(--radius-container)`，无阴影；头部按 `[Method 语义徽章] [等宽路径] [右对齐中文说明]` 排列，窄屏允许自动换行。
- **行内代码（`td code`, `.endpoint p code`, `.error-list code`）**：改为 `background: var(--app-surface); color: var(--app-ink); border: 1px solid var(--app-line); border-radius: var(--radius-inner); padding: 0.08em 0.35em;`，确保浅/暗主题下对比度 ≥ 4.5:1。
- **参数表（`.table-wrap`, `table`）**：外层 `1px solid var(--app-line)` + `var(--radius-element)`，表头 `--app-paper` 背景 + `--app-muted` 文字，单元格保持 `--app-white` 背景与 `1px solid var(--app-line)` 横线，宽表支持横向滚动。
- **代码块与复制按钮（`.code-block`）**：代码块使用 `--app-paper` 背景 + `1px solid var(--app-line)` + `--app-ink` 等宽字；右上角复制按钮改为 `--app-white` 底、`1px solid var(--app-line)` 边框、`--app-ink` 文字（悬浮 `--app-surface`），复制后给出明确文本反馈（如「已复制」）。
- **焦点与状态**：所有 Tab、复制按钮、链接均保留 `2px solid var(--app-wave)` 的 `:focus-visible` 焦点环；加载中继续使用 `serviceFrameStyle` 的 `visibility: hidden → visible` 防止未注入主题前闪屏；加载失败或无数据时沿用工作台可读提示，不暴露裸堆栈。

## 4. 迁移顺序与验收标准

### 迁移顺序
1. **`web/src/features/api/service-theme.ts`**：同步宿主 `color-scheme` 到 iframe 根节点（不再仅依赖 `light`）。
2. **`web/src/features/api/api-documentation.tsx`**：给宿主头部补齐对齐工作台的内边距（或直接交由单层文档头部渲染，消除双标题/贴边）。
3. **`frontend/src/workbench-theme.css`**：
   - 隐藏 `page="api"` 内部 `<header>`，去掉 `.api-guide` 外层边框和多余 padding；
   - 将 `.api-tabs` 调整为底边线 Tab 风格；
   - 修复 `td code` / `.endpoint p code` / `.error-list code` 的 `#72dfef` 遗漏；
   - 修复 `.code-block button` 的深蓝 `#151e30` 残留；
   - 为 `.method.{get,post,patch,delete}` 补齐浅/暗主题均可读的语义色。
4. **重新构建 `frontend/` 与 `web/` 产物并运行 `api-docs.spec.ts` 及 `vos-shell-transcribe.spec.ts` 验证。**

### 验收标准
- [ ] 打开「API 文档」不再出现贴边页头、重复语言选择栏和卡片套娃。
- [ ] 纸白与墨黑主题下，行内代码、表格、代码块和复制按钮文字清晰可读（无 `#72dfef` 或 `#151e30` 暗黑残留）。
- [ ] `GET` / `POST` / `PATCH` / `DELETE` 方法徽章具有清晰语义区分。
- [ ] `1440px` / `1024px` / `768px` 视口下无页面级横向溢出，`api-docs.spec.ts` 中英文用例均通过。
