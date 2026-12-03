export function onBrowserResume(resume: () => void, signal: AbortSignal) {
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') resume();
  }, { signal });
  window.addEventListener('online', resume, { signal });
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) resume();
  }, { signal });
}
