'use client';

import { useSyncExternalStore } from 'react';

const NARROW_VIEWPORT = '(width < 48rem)';

function subscribe(onChange: () => void) {
  const query = window.matchMedia(NARROW_VIEWPORT);
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
}

export function useNarrowViewport() {
  return useSyncExternalStore(subscribe, () => window.matchMedia(NARROW_VIEWPORT).matches, () => false);
}
