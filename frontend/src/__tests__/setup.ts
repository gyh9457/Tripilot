import '@testing-library/jest-dom/vitest';

// jsdom 缺少以下浏览器 API,assistant-ui 的 Styled Thread 在渲染/滚动时会用到。
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

class IntersectionObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
  takeRecords() {
    return [];
  }
}

if (!('ResizeObserver' in globalThis)) {
  globalThis.ResizeObserver = ResizeObserverStub;
}
if (!('IntersectionObserver' in globalThis)) {
  // @ts-expect-error 测试桩
  globalThis.IntersectionObserver = IntersectionObserverStub;
}
if (!window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList;
}
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => {};
}
if (!Element.prototype.scrollTo) {
  Element.prototype.scrollTo = () => {};
}

// jsdom has no Web Locks. This test-only origin queue models its async lock
// lifetime; cross-page tests share this primitive between separate API modules.
const testLocks = new Map<string, Promise<void>>();
Object.defineProperty(navigator, 'locks', {
  configurable: true,
  value: {
    request<T>(name: string, callback: () => Promise<T>): Promise<T> {
      const result = (testLocks.get(name) ?? Promise.resolve()).then(callback);
      testLocks.set(name, result.then(() => undefined, () => undefined));
      return result;
    },
  },
});
