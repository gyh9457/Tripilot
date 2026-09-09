// 供 vitest.node-jsdom.config.ts 使用的 jsdom 引导。
//
// 为什么需要它：vitest 的 `environment: 'jsdom'` 会在 **worker 启动阶段**加载整棵 jsdom
// 依赖树，在受限/低配环境（CI 容器、沙箱）里常超过 vitest 内部写死的
// `START_TIMEOUT = 6e4`（vitest/dist/chunks/cli-api.*.js），报
// "Timeout waiting for worker to respond" 且该值无任何配置项可调。
//
// 绕法：worker 仍以 `environment: 'node'` 启动（快），再在 setupFiles 里手动
// 建一个 JSDOM 实例并把需要的全局注入 globalThis。jsdom 的加载因此发生在
// **测试运行阶段**，不再受 worker 启动超时限制。
//
// 代价：比原生 jsdom 环境慢（每 worker 约 40–90s 引导），但至少能跑出结果。
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  url: 'http://localhost/',
  pretendToBeVisual: true,
});

const g = globalThis as unknown as Record<string, unknown>;
const w = dom.window as unknown as Record<string, unknown>;

g.window = dom.window;
g.document = dom.window.document;

// navigator 在 Node 22 是只读 getter，必须 defineProperty 覆盖
Object.defineProperty(g, 'navigator', {
  value: dom.window.navigator,
  configurable: true,
  writable: true,
});

const copy = (key: string) => {
  if (w[key] !== undefined && g[key] === undefined) g[key] = w[key];
};

// 白名单式注入：新增用例若报 `xxx is not defined`，优先往这里补，
// 而不是怀疑组件本身有问题。
[
  // DOM 基础
  'HTMLElement',
  'HTMLInputElement',
  'HTMLButtonElement',
  'HTMLAnchorElement',
  'HTMLTextAreaElement',
  'HTMLFormElement',
  'HTMLSelectElement',
  'HTMLDivElement',
  'HTMLSpanElement',
  'SVGElement',
  'Element',
  'Node',
  'NodeList',
  'DocumentFragment',
  'Text',
  'Range',
  // 事件
  'Event',
  'CustomEvent',
  'MouseEvent',
  'KeyboardEvent',
  'FocusEvent',
  'InputEvent',
  'WheelEvent',
  'TouchEvent',
  'DragEvent',
  'ClipboardEvent',
  'StorageEvent',
  // 布局 / 观察器
  'DOMRect',
  'DOMParser',
  'XMLSerializer',
  'getComputedStyle',
  'requestAnimationFrame',
  'cancelAnimationFrame',
  'MutationObserver',
  'IntersectionObserver',
  'ResizeObserver',
  'matchMedia',
  // 存储 —— sessionStorage / localStorage 必须显式注入，
  // 否则组件或测试里裸用会 ReferenceError
  'sessionStorage',
  'localStorage',
  'Storage',
  // 其它
  'location',
  'history',
  'screen',
  'CSS',
  'Image',
  'URL',
  'Blob',
  'File',
  'FileList',
  'DataTransfer',
].forEach(copy);

// jsdom 未实现 PointerEvent，兜底指向 MouseEvent（user-event 会据此降级）
if (g.PointerEvent === undefined) {
  g.PointerEvent = w.MouseEvent;
}
