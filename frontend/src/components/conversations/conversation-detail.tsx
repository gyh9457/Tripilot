'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import { api } from '@/lib/api';
import type { ConversationDetail as ConversationDetailData, Trip } from '@/types';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { DayTimeline } from '@/components/trips/day-timeline';
import { deriveConversationTitle } from '@/lib/assistant/flow-state';

// 只读行程视图:进入「查看行程」后仅呈现关联行程的结构化时间线,不渲染对话历史、
// 不提供输入能力、不触发 LLM。标题由关联行程派生(与续聊头部同源),无行程时提示尚未生成。
export function ConversationDetail({ id }: { id: string }) {
  const [data, setData] = useState<ConversationDetailData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [trip, setTrip] = useState<Trip | null>(null);
  const [tripLoading, setTripLoading] = useState(false);
  const [tripError, setTripError] = useState('');

  useEffect(() => {
    let cancelled = false;
    api.conversations
      .get(id)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        // 只读行程视图仅取会话携带的 trip_id 去拉关联行程,对话消息不再消费(D1)。
        if (d.trip_id) {
          setTripLoading(true);
          api.trips
            .get(d.trip_id)
            .then((t) => {
              if (!cancelled) setTrip(t);
            })
            .catch(() => {
              if (!cancelled) setTripError('加载行程失败');
            })
            .finally(() => {
              if (!cancelled) setTripLoading(false);
            });
        }
      })
      .catch(() => {
        if (!cancelled) setError('加载会话失败');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  const title = deriveConversationTitle(trip);

  return (
    <div className="tripilot-readonly-itinerary">
      {/* 只读行程视图由会话的「查看行程」进入，返回目标是该会话的续聊态（去掉 readonly），
          而非根路径新建形态——后者会丢失当前会话上下文。 */}
      <div className={`tripilot-itinerary-back ${loading || !data ? 'md:hidden' : ''}`}>
        <Link
          href={`/conversations/${id}`}
          className="mb-4 inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-primary max-md:mb-0 max-md:min-h-12 max-md:font-semibold max-md:text-primary"
        >
          <ArrowLeft className="size-4" aria-hidden="true" /> 返回会话
        </Link>
      </div>

      {loading || tripLoading ? (
        <div className={loading ? 'py-24' : undefined}>
          <Skeleton className="mb-6 h-5 w-40" />
          <div className="space-y-6">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
            {loading && <Skeleton className="h-24 w-full" />}
          </div>
        </div>
      ) : !data ? (
        <div className="flex flex-col items-center justify-center py-24">
          <p className="text-muted-foreground">{error || '会话不存在'}</p>
          <Link href="/" className="mt-4 hidden md:inline-flex">
            <Button variant="outline">返回新对话</Button>
          </Link>
        </div>
      ) : tripError ? (
        <div className="flex flex-col items-center justify-center py-24">
          <p className="text-muted-foreground">{tripError}</p>
        </div>
      ) : !trip || trip.days.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-24">
          <p className="text-muted-foreground">该会话尚未生成行程</p>
        </div>
      ) : (
        <div>
          <h1 className="mb-6 text-[18px] font-semibold max-md:mt-5 max-md:mb-5 max-md:text-[28px] max-md:font-bold max-md:tracking-tight">{title}</h1>
          <div className="mt-8 max-md:mt-4">
            <h2 className="mb-4 text-[18px] font-semibold max-md:sr-only">行程方案</h2>
            <div className="space-y-6 max-md:space-y-4">
              {trip.days.map((day) => (
                <DayTimeline key={day.id} day={day} />
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
