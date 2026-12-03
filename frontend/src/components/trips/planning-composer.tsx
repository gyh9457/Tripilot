'use client';

import { useEffect, useId, useState } from 'react';
import { ArrowUpIcon, SquareIcon } from 'lucide-react';
import type { ThreadRuntime } from '@assistant-ui/react';
import { waitForCancellation, waitForExecution } from '@/lib/operation-cancellation';
import { useNarrowViewport } from '@/lib/use-narrow-viewport';

interface PendingMessage {
  id: string;
  text: string;
}
interface ComposerState {
  pending: PendingMessage[];
  saved: PendingMessage[];
  draft: string;
}
const empty = (): ComposerState => ({ pending: [], saved: [], draft: '' });
const storageKey = (id: string) => `tripilot:composer:${id}`;
function read(id: string): ComposerState {
  try {
    const state: ComposerState = JSON.parse(localStorage.getItem(storageKey(id)) ?? 'null') ?? empty();
    const cancelled = new Set<string>(JSON.parse(localStorage.getItem(`tripilot:cancelled-queue:${id}`) ?? '[]'));
    return {
      ...state,
      pending: state.pending.filter((item) => !cancelled.has(item.id)),
      saved: [...state.saved, ...state.pending.filter((item) => cancelled.has(item.id) && !state.saved.some((saved) => saved.id === item.id))],
    };
  } catch {
    return empty();
  }
}

export function PlanningComposer({
  runtime,
  conversationId,
  busy,
  placeholder,
  onStop,
  onViewProgress,
  startPlanning = false,
}: {
  runtime: ThreadRuntime;
  conversationId: string | null;
  busy: boolean;
  placeholder: string;
  onStop: () => void;
  onViewProgress?: () => void;
  startPlanning?: boolean;
}) {
  const [state, setState] = useState<ComposerState>(() =>
    conversationId ? read(conversationId) : empty(),
  );
  const [running, setRunning] = useState(() => runtime.getState().isRunning);
  const [wake, setWake] = useState(0);
  const narrow = useNarrowViewport();
  const [queueOpen, setQueueOpen] = useState(false);
  const queueId = useId();
  const showStop = busy || running || state.pending.length > 0;
  const sendLabel = narrow && showStop ? '排队发送' : narrow && startPlanning ? '开始规划' : '发送';
  const update = (next: ComposerState, locked = false): Promise<void> => {
    const apply = () => {
      const latest = conversationId ? read(conversationId) : state;
      const merge = (
        before: PendingMessage[],
        after: PendingMessage[],
        current: PendingMessage[],
      ) => {
        const removed = new Set(
          before
            .filter((item) => !after.some((entry) => entry.id === item.id))
            .map((item) => item.id),
        );
        const edited = new Map(
          after
            .filter((item) =>
              before.some((entry) => entry.id === item.id && entry.text !== item.text),
            )
            .map((item) => [item.id, item]),
        );
        return [
          ...current
            .filter((item) => !removed.has(item.id))
            .map((item) => edited.get(item.id) ?? item),
          ...after.filter(
            (item) =>
              !before.some((entry) => entry.id === item.id) &&
              !current.some((entry) => entry.id === item.id),
          ),
        ];
      };
      const cancelled = new Set<string>(
        conversationId
          ? JSON.parse(localStorage.getItem(`tripilot:cancelled-queue:${conversationId}`) ?? '[]')
          : [],
      );
      const merged = {
        draft: next.draft === state.draft ? latest.draft : next.draft,
        pending: merge(state.pending, next.pending, latest.pending).filter(
          (item) => !cancelled.has(item.id),
        ),
        saved: merge(state.saved, next.saved, latest.saved),
      };
      if (conversationId) localStorage.setItem(storageKey(conversationId), JSON.stringify(merged));
      setState(merged);
      if (conversationId) {
        window.dispatchEvent(new CustomEvent('tripilot:composer-updated', { detail: conversationId }));
      }
    };
    if (conversationId && navigator.locks && !locked) {
      const cancelled = new Set<string>(
        JSON.parse(localStorage.getItem(`tripilot:cancelled-queue:${conversationId}`) ?? '[]'),
      );
      setState({ ...next, pending: next.pending.filter((item) => !cancelled.has(item.id)) });
      return navigator.locks.request(`tripilot:send:${conversationId}`, apply);
    }
    apply();
    return Promise.resolve();
  };
  useEffect(() => runtime.subscribe(() => setRunning(runtime.getState().isRunning)), [runtime]);
  useEffect(() => {
    if (!conversationId) return;
    // The first send can create a conversation while a draft already exists.
    if (!localStorage.getItem(storageKey(conversationId))) {
      localStorage.setItem(storageKey(conversationId), JSON.stringify(state));
    }
    const refresh = (event: StorageEvent) => {
      if (event.key === storageKey(conversationId)) setState(read(conversationId));
      if (
        event.key === `tripilot:active-operation:${conversationId}` ||
        event.key === `tripilot:cancel:${conversationId}`
      )
        setWake((value) => value + 1);
    };
    const receiveWrite = (event: Event) => {
      if ((event as CustomEvent<string>).detail === conversationId) setState(read(conversationId));
    };
    const resume = () => setWake((value) => value + 1);
    window.addEventListener('focus', resume);
    window.addEventListener('online', resume);
    window.addEventListener('tripilot:cancellation-resolved', resume);
    window.addEventListener('storage', refresh);
    window.addEventListener('tripilot:composer-updated', receiveWrite);
    return () => {
      window.removeEventListener('focus', resume);
      window.removeEventListener('online', resume);
      window.removeEventListener('tripilot:cancellation-resolved', resume);
      window.removeEventListener('storage', refresh);
      window.removeEventListener('tripilot:composer-updated', receiveWrite);
    };
    // A conversation is assigned only once for this mounted composer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId]);

  useEffect(() => {
    if (busy || running || !state.pending.length) return;
    const controller = new AbortController();
    const dispatch = async () => {
      const send = async () => {
        if (conversationId && localStorage.getItem(`tripilot:active-operation:${conversationId}`)) return;
        if (controller.signal.aborted || runtime.getState().isRunning) return;
        const latest = conversationId ? read(conversationId) : state;
        const cancelled = new Set<string>(
          conversationId
            ? JSON.parse(localStorage.getItem(`tripilot:cancelled-queue:${conversationId}`) ?? '[]')
            : [],
        );
        const next = latest.pending.find((item) => !cancelled.has(item.id));
        if (!next || next.id !== state.pending[0].id) return;
        if (conversationId) {
          const epoch = localStorage.getItem(`tripilot:stop-epoch:${conversationId}`) ?? '';
          localStorage.setItem(
            `tripilot:dispatch:${conversationId}`,
            JSON.stringify({ operationId: next.id, epoch }),
          );
          localStorage.setItem(`tripilot:active-operation:${conversationId}`, next.id);
        }
        await update(
          { ...latest, pending: latest.pending.filter((item) => item.id !== next.id) },
          true,
        );
        runtime.append({ role: 'user', content: [{ type: 'text', text: next.text }] });
      };
      try {
        if (conversationId && (!(await waitForCancellation(conversationId, controller.signal)) || !(await waitForExecution(conversationId, controller.signal)))) return;
        if (conversationId && navigator.locks)
          await navigator.locks.request(`tripilot:send:${conversationId}`, send);
        else await send();
      } catch {
        // Cancellation recovery stays internal and the pending text remains editable.
      }
    };
    void dispatch();
    return () => controller.abort();
    // State is re-read under the cross-tab dispatch lock.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy, running, conversationId, state.pending, runtime, wake]);

  const stop = () => {
    const latest = conversationId ? read(conversationId) : state;
    const pending = [...new Map([...latest.pending, ...state.pending].map((item) => [item.id, item])).values()];
    if (conversationId) {
      const key = `tripilot:cancelled-queue:${conversationId}`;
      const cancelled = new Set<string>(JSON.parse(localStorage.getItem(key) ?? '[]'));
      pending.forEach((message) => cancelled.add(message.id));
      localStorage.setItem(key, JSON.stringify([...cancelled]));
    }
    const saved = [
      ...latest.saved,
      ...pending.filter((item) => !latest.saved.some((entry) => entry.id === item.id)),
    ];
    const stoppedState = { ...latest, draft: state.draft, pending: [], saved };
    if (conversationId)
      localStorage.setItem(storageKey(conversationId), JSON.stringify(stoppedState));
    setState(stoppedState);
    onStop();
  };
  return (
    <div className="aui-composer-root relative flex w-full min-w-0 flex-col gap-2">
      {narrow && (showStop || state.saved.length > 0) && (
        <div className="flex min-h-11 flex-wrap items-center gap-x-2 text-sm">
          {showStop && (onViewProgress ? (
            <button type="button" className="min-h-11 rounded-lg px-2 font-medium text-primary hover:bg-primary-soft" onClick={onViewProgress}>查看当前进度</button>
          ) : <span className="text-muted-foreground">{busy ? '规划处理中' : running ? '正在回复' : '等待发送'}</span>)}
          {(state.pending.length > 0 || state.saved.length > 0) && (
            <button type="button" aria-expanded={queueOpen} aria-controls={queueId}
              className="min-h-11 rounded-lg px-2 font-medium text-primary hover:bg-primary-soft" onClick={() => setQueueOpen(!queueOpen)}>
              {state.pending.length > 0 && `待发送 ${state.pending.length} 条`}
              {state.pending.length > 0 && state.saved.length > 0 && ' · '}
              {state.saved.length > 0 && `已保留 ${state.saved.length} 条`}
            </button>
          )}
          {showStop && <button type="button" className="ml-auto min-h-11 rounded-xl border bg-card px-3" onClick={stop}>停止</button>}
        </div>
      )}
      {(state.saved.length > 0 || state.pending.length > 0) && (
        <div id={queueId} className={narrow && !queueOpen ? 'hidden' : 'flex flex-col gap-2 max-md:max-h-[calc(var(--tripilot-viewport-height,100dvh)*0.2)] max-md:overflow-y-auto'}>
          {[...state.saved, ...state.pending].map((message) => {
            const pending = state.pending.some((item) => item.id === message.id);
            return (
              <div
                key={message.id}
                className="flex shrink-0 items-center gap-2 rounded-lg border border-border p-2"
              >
                <textarea
                  aria-label={pending ? '待发送消息' : '保留的消息'}
                  value={message.text}
                  onChange={(event) =>
                    update({
                      ...state,
                      [pending ? 'pending' : 'saved']: (pending ? state.pending : state.saved).map(
                        (item) =>
                          item.id === message.id ? { ...item, text: event.target.value } : item,
                      ),
                    })
                  }
                  className="min-w-0 flex-1 resize-none bg-transparent text-base md:text-sm"
                />
                <button
                  type="button"
                  className="shrink-0 max-md:min-h-11 max-md:min-w-11"
                  onClick={() => {
                    if (pending && conversationId) {
                      const key = `tripilot:cancelled-queue:${conversationId}`;
                      const cancelled = new Set<string>(JSON.parse(localStorage.getItem(key) ?? '[]'));
                      cancelled.add(message.id);
                      localStorage.setItem(key, JSON.stringify([...cancelled]));
                    }
                    void update(
                      pending
                        ? {
                            ...state,
                            pending: state.pending.filter((item) => item.id !== message.id),
                            saved: [...state.saved, message],
                          }
                        : {
                            ...state,
                            saved: state.saved.filter((item) => item.id !== message.id),
                            pending: [...state.pending, { ...message, id: crypto.randomUUID() }],
                          },
                    );
                  }}
                >
                  {pending ? '撤回' : '发送'}
                </button>
              </div>
            );
          })}
        </div>
      )}
      <form
        className={`flex w-full rounded-2xl border border-border bg-background p-3 max-md:rounded-[1.25rem] max-md:bg-card max-md:shadow-sm max-md:focus-within:border-primary/60 ${narrow && !startPlanning ? 'items-end gap-2' : 'flex-col'}`}
        onSubmit={(event) => {
          event.preventDefault();
          if (!state.draft.trim()) return;
          update({
            ...state,
            draft: '',
            pending: [...state.pending, { id: crypto.randomUUID(), text: state.draft.trim() }],
          });
        }}
      >
        <textarea
          aria-label="Message input"
          placeholder={placeholder}
          enterKeyHint={narrow || !showStop ? 'enter' : 'send'}
          value={state.draft}
          onChange={(event) => update({ ...state, draft: event.target.value })}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
            if (narrow) return;
            if (!showStop && window.matchMedia('(pointer: coarse) and (not (any-pointer: fine))').matches) return;
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }}
          className="aui-composer-input min-h-10 w-full min-w-0 resize-none bg-transparent px-2.5 py-1 outline-none max-md:text-base"
          rows={narrow && startPlanning ? 3 : narrow ? 2 : 1}
        />
        <div className="flex justify-end gap-2">
          {showStop && !narrow ? (
            <button
              type="button"
              aria-label="Stop generating"
              className="flex size-7 items-center justify-center rounded-full bg-primary text-primary-foreground max-md:size-11"
              onClick={(event) => {
                event.preventDefault();
                stop();
              }}
            >
              <SquareIcon className="size-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="submit"
              aria-label={sendLabel}
              disabled={!state.draft.trim()}
              className={narrow
                ? `min-h-11 shrink-0 whitespace-nowrap rounded-xl bg-primary px-3 text-sm font-semibold text-primary-foreground disabled:bg-primary-soft disabled:text-muted-foreground ${startPlanning ? 'mt-2 w-full' : ''}`
                : 'flex size-7 items-center justify-center rounded-full bg-primary text-primary-foreground disabled:opacity-50'}
            >
              {narrow ? sendLabel : <ArrowUpIcon className="size-4" />}
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
