'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import type { ConversationDetail as ConversationDetailData, Trip } from '@/types';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { DayTimeline } from '@/components/trips/day-timeline';
import { GenerationFailureBubble } from '@/components/trips/generation-failure-bubble';

// 只读回放(D3):自绘轻量消息列表,不复用 assistant-ui 的 Thread(其输入框无关闭开关,
// 且 vendored 源码会被命令行工具覆盖)。此处只渲染历史,不提供任何输入能力,也不触发 LLM。
export function ConversationDetail({ id }: { id: string }) {
  const [data, setData] = useState<ConversationDetailData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [trip, setTrip] = useState<Trip | null>(null);
  const [tripLoading, setTripLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.conversations
      .get(id)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        // 只读视图补行程时间线（G1/D5）：会话详情已携带关联 trip_id，
        // 二次拉取结构化 days/items 在消息区下方只读渲染。
        if (d.trip_id) {
          setTripLoading(true);
          api.trips
            .get(d.trip_id)
            .then((t) => {
              if (!cancelled) setTrip(t);
            })
            .catch(() => {
              // 时间线加载失败不阻断消息回放，仅不展示时间线。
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

  if (loading) {
    return (
      <div className="py-24">
        <Skeleton className="mb-6 h-5 w-40" />
        <div className="space-y-4">
          <Skeleton className="h-16 w-3/4" />
          <Skeleton className="ml-auto h-16 w-2/3" />
          <Skeleton className="h-16 w-11/12" />
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="flex flex-col items-center justify-center py-24">
        <p className="text-muted-foreground">{error || '会话不存在'}</p>
        <Link href="/" className="mt-4">
          <Button variant="outline">返回新对话</Button>
        </Link>
      </div>
    );
  }

  const firstUser = data.messages.find((m) => m.role === 'user');
  const title = firstUser
    ? firstUser.content.length > 30
      ? `${firstUser.content.slice(0, 30)}…`
      : firstUser.content
    : '对话回放';

  return (
    <div>
      {/* 只读回放由会话的「查看行程」进入，返回目标是该会话的续聊态（去掉 readonly），
          而非根路径新建形态——后者会丢失当前会话上下文。 */}
      <Link
        href={`/conversations/${id}`}
        className="mb-4 inline-block text-sm text-muted-foreground hover:text-primary"
      >
        ← 返回会话
      </Link>

      <h1 className="mb-6 text-[18px] font-semibold">{title}</h1>

      {data.messages.length === 0 ? (
        <p className="text-sm text-muted-foreground">暂无消息</p>
      ) : (
        <div className="space-y-4">
          {data.messages.map((m) => {
            // 失败消息采用专用气泡呈现（D4），其余用通用气泡。
            if (m.type === 'GENERATION_FAILED') {
              return <GenerationFailureBubble key={m.id} message={m} />;
            }
            return (
              <div key={m.id} className={m.role === 'user' ? 'text-right' : 'text-left'}>
                <div
                  className={
                    m.role === 'user'
                      ? 'inline-block max-w-[80%] rounded-2xl bg-primary px-4 py-2 text-primary-foreground'
                      : 'inline-block max-w-[80%] rounded-2xl bg-muted px-4 py-2'
                  }
                >
                  {m.content}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {tripLoading && (
        <div className="mt-8 space-y-4">
          <Skeleton className="h-6 w-32" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      )}

      {trip && trip.days.length > 0 && (
        <div className="mt-8">
          <h2 className="mb-4 text-[18px] font-semibold">行程方案</h2>
          <div className="space-y-6">
            {trip.days.map((day) => (
              <DayTimeline key={day.id} day={day} />
            ))}
          </div>
        </div>
      )}

    </div>
  );
}
