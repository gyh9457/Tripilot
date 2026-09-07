'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useEffect, useState } from 'react';
import { api, streamTripStatus } from '@/lib/api';
import { Trip } from '@/types';
import { StatusBadge } from '@/components/trips/status-badge';
import { DayTimeline } from '@/components/trips/day-timeline';
import { formatDateRange, daysBetween } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { DeleteButton } from '@/components/trips/delete-button';

export default function TripDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [trip, setTrip] = useState<Trip | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    api.trips
      .get(id)
      .then((t) => {
        if (!cancelled) setTrip(t);
      })
      .catch(() => {
        if (!cancelled) setError('加载行程失败');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  // 生成中(PLANNING) → 订阅状态流(SSE)
  useEffect(() => {
    if (!trip || trip.status !== 'PLANNING') return;

    const controller = new AbortController();
    streamTripStatus(
      id,
      (event) => {
        setTrip((prev) => (prev ? { ...prev, status: event.status } : prev));
      },
      controller.signal,
    );

    return () => {
      controller.abort();
    };
  }, [id, trip?.status]);

  // 生成完成(终态)后拉取全量行程(若 SSE 仅推送了 status 而未携带 days)
  useEffect(() => {
    if (!trip || trip.status === 'PLANNING' || (trip.days?.length ?? 0) > 0) return;

    let cancelled = false;
    api.trips
      .get(id)
      .then((full) => {
        if (!cancelled) setTrip(full);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [id, trip?.status, trip?.days?.length]);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
      </div>
    );
  }

  if (!trip) {
    return (
      <div className="flex flex-col items-center justify-center py-24">
        <p className="text-muted-foreground">{error || '行程不存在'}</p>
        <Link href="/trips" className="mt-4">
          <Button variant="outline">返回行程列表</Button>
        </Link>
      </div>
    );
  }

  if (trip.status === 'PLANNING') {
    return (
      <div className="flex flex-col items-center justify-center py-24">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
        <p className="mt-4 text-muted-foreground">正在生成你的行程…</p>
      </div>
    );
  }

  const days = daysBetween(trip.date_range.start_date, trip.date_range.end_date);

  return (
    <div>
      {/* 返回链接 */}
      <Link href="/trips" className="mb-4 inline-block text-sm text-muted-foreground hover:text-primary">
        ← 我的行程
      </Link>

      {/* 行程概览 */}
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">
            {trip.destination.city} · {trip.destination.country}
          </h1>
          <p className="mt-1 text-muted-foreground">
            {formatDateRange(trip.date_range.start_date, trip.date_range.end_date)} · {days} 天
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <StatusBadge status={trip.status} />
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
              {trip.preferences.budget_level === 'budget' ? '经济' : trip.preferences.budget_level === 'luxury' ? '高端' : '中等'}预算
            </span>
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
              {trip.preferences.pace === 'relaxed' ? '悠闲' : trip.preferences.pace === 'intensive' ? '紧凑' : '适中'}节奏
            </span>
            {trip.preferences.interests.map((i) => (
              <span key={i} className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                {i}
              </span>
            ))}
          </div>
        </div>

        <div className="flex gap-2">
          <Link href={`/trips/${trip.id}/edit`}>
            <Button variant="outline" size="sm">编辑</Button>
          </Link>
          <DeleteButton tripId={trip.id} />
        </div>
      </div>

      {/* 日时间线 (生成中 days 为空, 此处为空白, 依赖 SSE 推送终态后重取渲染) */}
      <div className="space-y-8">
        {trip.days.map((day) => (
          <DayTimeline key={day.id} day={day} />
        ))}
      </div>
    </div>
  );
}
