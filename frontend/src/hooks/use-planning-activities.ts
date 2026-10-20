'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import {
  mergeActivities,
  parseActivity,
  runIsActive,
  type ActivityEntry,
  type PlanningActivity,
  type PlanningRun,
} from '@/lib/planning-activity';
import { operationWasStopped } from '@/lib/operation-cancellation';

export function usePlanningActivities(
  conversationId: string | null,
  operationId: string | null,
  active: boolean,
) {
  const [runs, setRuns] = useState<PlanningRun[]>([]);
  const [entries, setEntries] = useState<Record<string, ActivityEntry[]>>({});
  const [errors, setErrors] = useState<Record<string, boolean>>({});
  const [listError, setListError] = useState(false);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const runsRef = useRef(runs);
  const entriesRef = useRef(entries);
  const cursors = useRef(new Map<string, number>());
  const inFlight = useRef(new Map<string, Promise<void>>());
  const frozen = useRef(new Set<string>());
  const staticRuns = useRef(new Set<string>());
  const frozenOperations = useRef(new Set<string>());
  const failures = useRef(new Map<string, number>());
  const mounted = useRef(true);
  const listFlight = useRef<Promise<void> | null>(null);
  const controller = useRef<AbortController | null>(null);
  const updateRuns = useCallback((items: PlanningRun[]) => {
    const map = new Map(runsRef.current.map((run) => [run.run_id, run]));
    for (const run of items) {
      const previous = map.get(run.run_id);
      map.set(
        run.run_id,
        previous && !runIsActive(previous.state) && runIsActive(run.state) ? previous : {
          ...run,
          result_version_id: previous?.result_version_id ?? run.result_version_id,
          revision: previous?.revision ?? run.revision,
          no_change: previous?.result_version_id ? previous.no_change ?? run.no_change : run.no_change,
        },
      );
    }
    runsRef.current = [...map.values()].sort(
      (a, b) =>
        Date.parse(a.created_at) - Date.parse(b.created_at) || a.run_id.localeCompare(b.run_id),
    );
    setRuns(runsRef.current);
  }, []);
  const store = useCallback((runId: string, items: PlanningActivity[]) => {
    entriesRef.current = {
      ...entriesRef.current,
      [runId]: mergeActivities(entriesRef.current[runId] ?? [], items),
    };
    setEntries(entriesRef.current);
  }, []);
  const freeze = useCallback(
    (id: string | null) => {
      if (!id || !conversationId || frozenOperations.current.has(id)) return;
      frozenOperations.current.add(id);
      if (!operationWasStopped(conversationId, id))
        localStorage.setItem(`tripilot:stopped:${conversationId}:${id}`, '1');
      const snapshots = new Map<string, ActivityEntry[]>();
      for (const [runId, items] of Object.entries(entriesRef.current)) {
        if (items[0]?.operation_id === id && items[0].conversation_id === conversationId)
          snapshots.set(runId, items);
      }
      for (const run of runsRef.current)
        if (run.operation_id === id && run.conversation_id === conversationId)
          snapshots.set(run.run_id, entriesRef.current[run.run_id] ?? []);
      for (const [runId, items] of snapshots) {
        frozen.current.add(runId);
        const key = `tripilot:activity-stop:${conversationId}:${runId}`;
        // First snapshot wins in storage; each mounted tab retains its own shown facts.
        if (localStorage.getItem(key) === null) localStorage.setItem(key, JSON.stringify(items));
      }
    },
    [conversationId],
  );
  const backfill = useCallback(
    (runId: string): Promise<void> => {
      const existing = inFlight.current.get(runId);
      if (existing) return existing;
      const run = runsRef.current.find((run) => run.run_id === runId);
      if (
        !run ||
        operationWasStopped(run.conversation_id, run.operation_id) ||
        frozenOperations.current.has(run.operation_id) ||
        frozen.current.has(runId) ||
        run.history_availability === 'legacy'
      )
        return Promise.resolve();
      const read = async () => {
        try {
          let more = true;
          // Only successful history pages advance this cursor; live seq never does.
          while (more && mounted.current && !frozen.current.has(runId)) {
            const cursor = cursors.current.get(runId) ?? 0;
            const page = await api.trips.activities(
              run.trip_id,
              runId,
              cursor,
              controller.current?.signal,
            );
            if (
              !mounted.current ||
              operationWasStopped(run.conversation_id, run.operation_id) ||
              frozenOperations.current.has(run.operation_id) ||
              frozen.current.has(runId)
            )
              return;
            const valid = page.items.filter(
              (e) =>
                e.run_id === runId &&
                e.trip_id === run.trip_id &&
                e.conversation_id === run.conversation_id &&
                e.operation_id === run.operation_id &&
                parseActivity(e),
            );
            store(runId, valid);
            if (page.next_seq < cursor || (page.has_more && page.next_seq <= cursor))
              throw new Error('Invalid activity cursor');
            cursors.current.set(runId, page.next_seq);
            updateRuns([
              { ...run, state: page.run_state, history_availability: page.history_availability },
            ]);
            setErrors((previous) => ({ ...previous, [runId]: false }));
            failures.current.delete(runId);
            more = page.has_more;
          }
        } catch {
          if (mounted.current && !controller.current?.signal.aborted) {
            failures.current.set(runId, (failures.current.get(runId) ?? 0) + 1);
            setErrors((previous) => ({ ...previous, [runId]: true }));
          }
        } finally {
          inFlight.current.delete(runId);
        }
      };
      const promise = read();
      inFlight.current.set(runId, promise);
      return promise;
    },
    [store, updateRuns],
  );
  const loadRuns = useCallback(
    (before?: string): Promise<void> => {
      if (!conversationId || !api.conversations.planningRuns) return Promise.resolve();
      if (listFlight.current) return listFlight.current;
      const read = async () => {
        setLoadingMore(true);
        try {
          const page = await api.conversations.planningRuns(
            conversationId,
            before,
            controller.current?.signal,
          );
          if (!mounted.current) return;
          updateRuns(page.items);
          if (before || !nextCursor) setNextCursor(page.next_cursor);
          setListError(false);
          for (const run of page.items) {
            const locallyStopped = operationWasStopped(conversationId, run.operation_id);
            const saved = localStorage.getItem(
              `tripilot:activity-stop:${conversationId}:${run.run_id}`,
            );
            if (locallyStopped || saved !== null) {
              frozenOperations.current.add(run.operation_id);
              frozen.current.add(run.run_id);
              if (!entriesRef.current[run.run_id]) {
                try {
                  store(run.run_id, saved ? JSON.parse(saved) : []);
                } catch {
                  store(run.run_id, []);
                }
              }
            } else if (['cancel_requested', 'cancelled'].includes(run.state)) {
              // Static history remains retryable; live events must never revive output.
              staticRuns.current.add(run.run_id);
              if (!entriesRef.current[run.run_id]) await backfill(run.run_id);
            } else if (runIsActive(run.state) || run.operation_id === operationId) {
              await backfill(run.run_id);
            }
          }
        } catch {
          if (mounted.current && !controller.current?.signal.aborted) setListError(true);
        } finally {
          listFlight.current = null;
          if (mounted.current) setLoadingMore(false);
        }
      };
      const promise = read();
      listFlight.current = promise;
      return promise;
    },
    [conversationId, operationId, nextCursor, updateRuns, backfill, store],
  );
  const loadRef = useRef(loadRuns);
  useEffect(() => {
    loadRef.current = loadRuns;
  }, [loadRuns]);
  useEffect(() => {
    mounted.current = true;
    controller.current = new AbortController();
    return () => {
      mounted.current = false;
      controller.current?.abort();
    };
  }, []);
  useEffect(() => {
    void (async () => {
      await listFlight.current;
      if (mounted.current) await loadRef.current();
    })();
  }, [conversationId, operationId, active]);
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => {
      for (const run of runsRef.current) {
        if (runIsActive(run.state) && (failures.current.get(run.run_id) ?? 0) < 3)
          void backfill(run.run_id);
      }
    }, 15_000);
    return () => clearInterval(timer);
  }, [active, backfill]);
  useEffect(() => {
    const receive = (event: StorageEvent) => {
      if (event.key !== null && !event.key.startsWith(`tripilot:stopped:${conversationId}:`))
        return;
      for (const run of runsRef.current)
        if (operationWasStopped(run.conversation_id, run.operation_id)) freeze(run.operation_id);
    };
    window.addEventListener('storage', receive);
    return () => window.removeEventListener('storage', receive);
  }, [conversationId, freeze]);
  const onActivity = useCallback(
    (event: PlanningActivity) => {
      if (
        !parseActivity(event) ||
        event.conversation_id !== conversationId ||
        operationWasStopped(event.conversation_id, event.operation_id) ||
        frozenOperations.current.has(event.operation_id) ||
        staticRuns.current.has(event.run_id) ||
        frozen.current.has(event.run_id)
      )
        return;
      store(event.run_id, [event]);
      if (!runsRef.current.some((run) => run.run_id === event.run_id)) void loadRef.current();
    },
    [conversationId, store],
  );
  const onOpen = useCallback(() => {
    void loadRef.current();
    for (const run of runsRef.current) if (runIsActive(run.state)) void backfill(run.run_id);
  }, [backfill]);
  return {
    runs,
    entries,
    errors,
    listError,
    nextCursor,
    loadingMore,
    backfill,
    freeze,
    onActivity,
    onOpen,
    refresh: useCallback(async () => {
      await listFlight.current;
      if (mounted.current) await loadRef.current();
    }, []),
    loadMore: useCallback(() => {
      if (nextCursor) void loadRef.current(nextCursor);
    }, [nextCursor]),
  };
}
