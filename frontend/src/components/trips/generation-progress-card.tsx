'use client';

import { useEffect, useState } from 'react';
import type { TripProgressEvent } from '@/lib/api';

const STAGE_LABELS: Record<TripProgressEvent['stage'], string> = {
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

export function GenerationProgressCard({
  destination,
  dayCount,
  progress,
  createdAt,
}: {
  destination?: string | null;
  dayCount?: number;
  progress?: TripProgressEvent | null;
  createdAt?: string | null;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  const startedAt = progress?.occurred_at ?? createdAt;
  const waitedSeconds = startedAt ? Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000)) : 0;
  const title = destination
    ? `正在为你规划${destination}${dayCount ? ` ${dayCount} 日` : ''}行程…`
    : '正在为你规划行程…';

  return (
    <div data-testid="generation-progress-card" className="flex w-full max-w-[520px] flex-col gap-3 rounded-md border border-border bg-card p-4">
      <p className="text-[15px] font-medium text-foreground">{title}</p>
      <p className="text-sm font-bold text-primary">{progress ? STAGE_LABELS[progress.stage] : '正在等待进度更新'}</p>
      <p className="text-xs text-muted-foreground">
        {waitedSeconds >= 30 ? '仍在处理中 · ' : ''}已等待 {waitedSeconds}s
      </p>
      <p className="text-xs text-muted-foreground">可以离开页面，完成后在行程列表中可见</p>
    </div>
  );
}
