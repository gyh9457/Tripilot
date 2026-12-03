'use client';

import { useEffect, useId, useState, type Ref } from 'react';
import { ChevronDown, LoaderCircle } from 'lucide-react';
import {
  ACTIVITY_LABELS,
  runIsActive,
  type ActivityEntry,
  type PlanningRun,
} from '@/lib/planning-activity';
import type { TripProgressEvent } from '@/lib/api';

const LEGACY_LABELS: Record<TripProgressEvent['stage'], string> = {
  queued: '已入队，等待开始',
  started: '正在准备行程',
  gathering_information: '正在查询地图信息',
  generating: '正在生成行程',
  validating: '正在校验行程',
  enriching: '正在完善行程封面',
  saving: '正在保存行程',
  completed: '行程已完成',
  failed: '生成失败',
};
export function PlanningActivityBlock({
  run,
  entries,
  stopped = false,
  error = false,
  onExpand,
  progress,
  disclosureRef,
}: {
  run: PlanningRun;
  entries: ActivityEntry[];
  stopped?: boolean;
  error?: boolean;
  onExpand?: () => void;
  progress?: TripProgressEvent | null;
  disclosureRef?: Ref<HTMLButtonElement>;
}) {
  const running = !stopped && runIsActive(run.state);
  const [disclosure, setDisclosure] = useState({ expanded: false, terminal: !running });
  if (!running && !disclosure.terminal) setDisclosure({ expanded: false, terminal: true });
  const [now, setNow] = useState(() => Date.now());
  const detailId = useId();
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running]);
  const activeEntries = entries.filter((item) => item.state === 'running');
  const current = (activeEntries.length ? activeEntries : entries).reduce<
    ActivityEntry | undefined
  >((latest, item) => (!latest || item.seq > latest.seq ? item : latest), undefined);
  const start =
    current?.started_at ??
    current?.occurred_at ??
    progress?.occurred_at ??
    run.started_at ??
    run.created_at;
  const seconds = start ? Math.max(0, Math.floor((now - Date.parse(start)) / 1000)) : 0;
  const title = running
    ? '正在规划'
    : !stopped && run.state === 'succeeded'
      ? '规划已完成'
      : '规划过程';
  const label = current
    ? ACTIVITY_LABELS[current.code]
    : progress
      ? LEGACY_LABELS[progress.stage]
      : '正在等待进度更新';
  const groups: ActivityEntry[][] = [];
  for (const item of entries) {
    const previous = groups.at(-1)?.[0];
    if (
      item.kind === 'tool' &&
      previous?.kind === 'tool' &&
      item.code === previous.code &&
      item.state === previous.state &&
      item.subject === previous.subject &&
      item.summary === previous.summary
    )
      groups[groups.length - 1].push(item);
    else groups.push([item]);
  }
  const stateLabel = (item: ActivityEntry) =>
    item.state === 'succeeded'
      ? '已完成'
      : item.state === 'failed'
        ? '未取得有效信息'
        : running
          ? '处理中'
          : '已记录开始';
  const activityLabel = (item: ActivityEntry) =>
    running && item.state === 'running'
      ? ACTIVITY_LABELS[item.code]
      : ACTIVITY_LABELS[item.code].replace(/^正在/, '');
  const activityRow = (item: ActivityEntry) => (
    <li key={item.activity_id} className="space-y-1">
      <p>
        {activityLabel(item)}{' '}
        <span className="text-xs text-muted-foreground">{stateLabel(item)}</span>
      </p>
      {item.kind === 'tool' && (
        <div className="text-xs text-muted-foreground">
          <p>来源：高德地图</p>
          {(item.started_at || item.occurred_at) && (
            <p>
              查询时间：
              <time dateTime={item.started_at || item.occurred_at}>
                {item.started_at || item.occurred_at}
              </time>
            </p>
          )}
        </div>
      )}
      {item.subject && <p className="text-muted-foreground">{item.subject}</p>}
      {item.summary && <p className="text-xs text-muted-foreground">{item.summary}</p>}
    </li>
  );
  return (
    <section
      data-testid="planning-activity-block"
      data-run-id={run.run_id}
      data-state={running ? 'running' : 'terminal'}
      className="my-2 text-sm max-md:rounded-2xl max-md:border max-md:bg-card max-md:px-3.5 max-md:shadow-sm"
    >
      <button
        ref={disclosureRef}
        type="button"
        aria-expanded={disclosure.expanded}
        aria-controls={detailId}
        className="flex w-full items-center gap-2 text-left font-medium max-md:min-h-11"
        onClick={() => {
          if (!disclosure.expanded) onExpand?.();
          setDisclosure((previous) => ({ ...previous, expanded: !previous.expanded }));
        }}
      >
        {running && (
          <LoaderCircle
            aria-hidden="true"
            className="h-4 w-4 animate-spin motion-reduce:animate-none"
          />
        )}
        <span>{title}</span>
        <span className="ml-auto text-xs text-muted-foreground md:hidden">{disclosure.expanded ? '收起过程' : '查看过程'}</span>
        <ChevronDown
          aria-hidden="true"
          className={`ml-auto h-4 w-4 max-md:ml-0 ${disclosure.expanded ? 'rotate-180' : ''}`}
        />
      </button>
      {running && (
        <div className="mt-3 space-y-2 max-md:mt-0 max-md:pb-3">
          <p className="font-medium text-primary">
            {label}
            {current?.subject ? ` · ${current.subject}` : ''}
          </p>
          <p className="hidden text-xs text-muted-foreground md:block">
            {seconds >= 30 ? '仍在处理中 · ' : ''}已等待 {seconds}s
          </p>
          <p className="hidden text-xs text-muted-foreground md:block">可以离开页面，完成后在行程列表中可见</p>
        </div>
      )}
      {run.history_availability === 'legacy' && (
        <p className="mt-2 text-xs text-muted-foreground">没有可回看的过程记录</p>
      )}
      {!running && !stopped && run.history_availability === 'partial' && (
        <p className="mt-2 text-xs text-muted-foreground">部分过程未记录</p>
      )}
      <div
        id={detailId}
        hidden={!disclosure.expanded}
        className="mt-3 space-y-3 border-t border-border pt-3 max-md:mb-3"
      >
        {entries.length > 0 && (
          <ol className="space-y-3">
            {groups.map((group) =>
              group.length === 1 ? (
                activityRow(group[0])
              ) : (
                <li key={group[0].activity_id}>
                  <details>
                    <summary className="cursor-pointer">
                      {activityLabel(group[0])} · <span>同类活动 {group.length} 次</span> ·{' '}
                      {stateLabel(group[0])}
                    </summary>
                    <ol className="mt-2 space-y-3 pl-4">{group.map(activityRow)}</ol>
                  </details>
                </li>
              ),
            )}
          </ol>
        )}
        {entries.length === 0 && run.history_availability !== 'legacy' && !error && (
          <p className="text-muted-foreground">暂无已记录活动</p>
        )}
        {error && (
          <div className="text-xs text-muted-foreground">
            <p>过程暂时无法读取</p>
            <button type="button" onClick={onExpand} className="mt-1 text-primary underline">
              重新读取过程
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
