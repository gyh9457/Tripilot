'use client';

import { useEffect, useState } from 'react';
import {
  GENERATION_STAGES,
  STAGE_INTERVAL_MS,
  deriveHonestWaitState,
} from '@/lib/assistant/flow-state';

/**
 * 生成卡片（conversation-flow-ui D2）：阶段清单 + 进度条 + 可离开说明。
 *
 * 后端不推阶段，阶段由前端按固定节奏近似推进；终态到达时由 `done` 立即置满，
 * 超时则进入「诚实等待态」（generation-hardening D4）：显示「仍在生成 · 已等待 Xs / 预计还需约 Ys」，
 * 不再假装完成。界面不显示数字百分比。
 */
export function GenerationProgressCard({
  destination,
  dayCount,
  done = false,
  createdAt,
}: {
  destination?: string | null;
  dayCount?: number;
  done?: boolean;
  createdAt?: string | null;
}) {
  const [stage, setStage] = useState(0);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (done) return;
    const timer = setInterval(() => {
      setStage((current) => (current < GENERATION_STAGES.length - 1 ? current + 1 : current));
      setNow(Date.now());
    }, STAGE_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [done]);

  const title = destination
    ? `正在为你规划${destination}${dayCount ? ` ${dayCount} 日` : ''}行程…`
    : '正在为你规划行程…';
  const progress = done ? 100 : (stage / GENERATION_STAGES.length) * 100 + 12.5;

  // generation-hardening D4：阶段走完仍未终态 → 诚实等待态。时间取自后端 created_at。
  const honest = deriveHonestWaitState({
    stageIndex: stage,
    stageCount: GENERATION_STAGES.length,
    createdAt,
    now,
  });

  return (
    <div
      data-testid="generation-progress-card"
      className="flex w-full max-w-[520px] flex-col gap-3 rounded-md border border-border bg-card p-4"
    >
      <p className="text-[15px] font-medium text-foreground">{title}</p>

      <ol className="flex flex-col gap-2">
        {GENERATION_STAGES.map((label, index) => {
          const isDone = done || index < stage;
          const isCurrent = !done && index === stage;
          return (
            <li
              key={label}
              data-stage-state={isDone ? 'done' : isCurrent ? 'current' : 'todo'}
              className={
                isDone
                  ? 'text-sm text-muted-foreground'
                  : isCurrent
                    ? 'text-sm font-bold text-primary'
                    : 'text-sm text-muted-foreground'
              }
            >
              <span aria-hidden className="mr-2">
                {isDone ? '✓' : isCurrent ? '●' : '○'}
              </span>
              {label}
            </li>
          );
        })}
      </ol>

      <div
        role="progressbar"
        aria-label="生成进度"
        data-progress={done ? 100 : Math.round(progress)}
        className="h-1.5 w-full overflow-hidden rounded-[3px] bg-secondary"
      >
        <div
          className="h-full rounded-[3px] bg-primary transition-[width] duration-300"
          style={{ width: `${progress}%` }}
        />
      </div>

      <p className="text-xs text-muted-foreground">
        {honest.waiting && !done
          ? `仍在生成 · 已等待 ${honest.waitedSeconds}s / 预计还需约 ${honest.estimatedRemainingSeconds}s`
          : '可以离开页面，完成后在行程列表中可见'}
      </p>
    </div>
  );
}
