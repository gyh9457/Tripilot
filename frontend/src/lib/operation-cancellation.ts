import { api } from '@/lib/api';

const key = (conversationId: string) => `tripilot:cancel:${conversationId}`;
export function clearPending(conversationId: string): void {
  localStorage.removeItem(key(conversationId));
  window.dispatchEvent(new Event('tripilot:cancellation-resolved'));
}
const terminal = (state: string) =>
  ['succeeded', 'failed', 'timed_out', 'interrupted', 'cancelled'].includes(state);

export function operationWasStopped(conversationId: string, operationId: string): boolean {
  return localStorage.getItem(`tripilot:stopped:${conversationId}:${operationId}`) !== null;
}

export function cancellationPending(conversationId: string): string | null {
  return localStorage.getItem(key(conversationId));
}

/** Persist before sending: a refresh or another tab must not revive this execution. */
export async function cancelOperation(conversationId: string, operationId: string): Promise<void> {
  localStorage.setItem(`tripilot:stopped:${conversationId}:${operationId}`, '1');
  localStorage.setItem(key(conversationId), operationId);
  try {
    const operation = await api.operations.cancel(operationId);
    if (terminal(operation.state) && cancellationPending(conversationId) === operationId) {
      clearPending(conversationId);
    }
  } catch {
    // Keep the identity for silent recovery, including admission racing the stop.
  }
}

/** New intent waits for the old owner to exit; never replay the cancelled turn. */
export async function waitForCancellation(
  conversationId: string,
  signal?: AbortSignal,
): Promise<boolean> {
  let attempts = 0;
  let reads = 0;
  let cancelledAfterAdmission = false;
  while (!signal?.aborted && reads < 30) {
    const operationId = cancellationPending(conversationId);
    if (!operationId) return true;
    reads += 1;
    let admitted = false;
    try {
      const operation = await api.operations.get(operationId, signal);
      admitted = true;
      if (terminal(operation.state)) {
        if (cancellationPending(conversationId) === operationId) clearPending(conversationId);
        continue;
      }
    } catch {
      // Unknown admission or a lost response: repeat the idempotent cancellation.
    }
    if (cancellationPending(conversationId) !== operationId) continue;
    if (attempts < 3 || (admitted && !cancelledAfterAdmission)) {
      attempts += 1;
      if (admitted) cancelledAfterAdmission = true;
      await cancelOperation(conversationId, operationId);
    }
    if (!cancellationPending(conversationId)) continue;
    await new Promise<void>((resolve) => {
      const done = () => {
        clearTimeout(timer);
        signal?.removeEventListener('abort', done);
        resolve();
      };
      const timer = setTimeout(done, 1000);
      signal?.addEventListener('abort', done, { once: true });
    });
  }
  if (signal?.aborted) throw new DOMException('Request aborted', 'AbortError');
  return !cancellationPending(conversationId);
}

/** A shared accepted/dispatching owner blocks every tab's next admission. */
export async function waitForExecution(
  conversationId: string,
  signal?: AbortSignal,
): Promise<boolean> {
  let unknownReads = 0;
  while (!signal?.aborted && unknownReads < 30) {
    const operationId = localStorage.getItem(`tripilot:active-operation:${conversationId}`);
    if (!operationId) return true;
    try {
      const operation = await api.operations.get(operationId, signal);
      if (terminal(operation.state)) {
        releaseExecution(conversationId, operationId);
        return true;
      }
    } catch {
      unknownReads += 1;
      /* Unknown admission has a finite recovery budget; accepted work is observed until terminal. */
    }
    await new Promise<void>((resolve) => {
      const done = () => {
        clearTimeout(timer);
        signal?.removeEventListener('abort', done);
        resolve();
      };
      const timer = setTimeout(done, 5000);
      signal?.addEventListener('abort', done, { once: true });
    });
  }
  return false;
}

export function releaseExecution(conversationId: string, operationId: string | null): void {
  const key = `tripilot:active-operation:${conversationId}`;
  if (operationId && localStorage.getItem(key) === operationId) {
    localStorage.removeItem(key);
    window.dispatchEvent(new Event('tripilot:cancellation-resolved'));
  }
}

/** No network submission happened: this identity cannot own backend resources. */
export function abandonDispatch(conversationId: string, operationId: string): void {
  releaseExecution(conversationId, operationId);
  if (cancellationPending(conversationId) === operationId) clearPending(conversationId);
}
