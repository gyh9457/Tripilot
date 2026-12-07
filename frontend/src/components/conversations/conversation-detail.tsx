'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, Calendar, MapPin } from 'lucide-react';
import { api } from '@/lib/api';
import type { ConversationDetail as ConversationDetailData, Day, Trip } from '@/types';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { DayTimeline, itineraryDayAnchor, localItineraryDate } from '@/components/trips/day-timeline';
import { deriveConversationTitle } from '@/lib/assistant/flow-state';
import { formatDate, formatDateRange } from '@/lib/utils';

const paceLabels = new Map([
  ['relaxed', '轻松慢游'],
  ['moderate', '节奏适中'],
  ['packed', '紧凑充实'],
]);

const budgetLabels = new Map([
  ['low', '经济实惠'],
  ['medium', '舒适预算'],
  ['high', '品质优享'],
]);

function ItinerarySummary({ trip }: { trip: Trip }) {
  const { destination, date_range: dates, preferences, days } = trip;
  const totalStops = days.reduce((sum, day) => sum + day.items.length, 0);
  const preferenceTags = [
    paceLabels.get(preferences.pace),
    budgetLabels.get(preferences.budget_level),
    preferences.accommodation_type?.trim(),
    ...(preferences.interests ?? []).map((interest) => interest.trim()),
  ];
  const tags = [...new Set(preferenceTags.filter((tag) => Boolean(tag)))];

  return (
    <header className="rounded-2xl border border-border/80 bg-linear-to-br from-primary-soft/70 via-card to-card p-7 shadow-[0_2px_12px_-4px_rgba(27,30,33,0.06)] max-md:p-5">
      <p className="flex items-center gap-1.5 text-xs font-semibold text-primary">
        <MapPin className="size-3.5 shrink-0" aria-hidden="true" />
        <span>{[destination.city, destination.region].filter(Boolean).join(' · ')}</span>
      </p>
      <h1 className="mt-2 text-[28px] leading-tight font-bold tracking-tight text-foreground max-md:text-2xl">
        {deriveConversationTitle(trip)}
      </h1>
      <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1.5 text-[13px] text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <Calendar className="size-3.5 shrink-0" aria-hidden="true" />
          {formatDateRange(localItineraryDate(dates.start_date), localItineraryDate(dates.end_date))}
        </span>
        <span className="inline-flex items-center gap-2 whitespace-nowrap">
          <span aria-hidden="true" className="opacity-50">·</span>
          <span>{days.length} 天 · {totalStops} 项安排</span>
        </span>
      </div>
      {tags.length > 0 && (
        <ul className="mt-4 flex flex-wrap gap-1.5" aria-label="旅行偏好">
          {tags.map((tag) => (
            <li key={tag} className="rounded-full bg-primary-soft/65 px-2.5 py-1 text-xs text-primary-600">
              {tag}
            </li>
          ))}
        </ul>
      )}
    </header>
  );
}

function ItinerarySchedule({ days }: { days: Day[] }) {
  const [activeDayId, setActiveDayId] = useState(days[0]?.id);

  return (
    <>
      <h2 className="sr-only">行程方案</h2>
      {days.length > 1 && (
        <nav
          aria-label="按天跳转"
          className="sticky top-(--itinerary-back-height) z-10 mt-3 bg-background/90 py-2 backdrop-blur-md"
        >
          <div className="flex w-fit max-w-full gap-0.5 overflow-x-auto rounded-2xl bg-secondary/85 p-1">
            {days.map((day) => {
              const active = day.id === activeDayId;
              const anchor = itineraryDayAnchor(day.id);
              return (
                <a
                  key={day.id}
                  href={`#${anchor}`}
                  aria-current={active ? 'location' : undefined}
                  onClick={(event) => {
                    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                    const target = document.getElementById(anchor);
                    if (!target) return;
                    event.preventDefault();
                    setActiveDayId(day.id);
                    target.focus({ preventScroll: true });
                    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
                    target.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
                  }}
                  className={`inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs whitespace-nowrap transition-colors focus-visible:outline-offset-[-2px] ${
                    active
                      ? 'bg-card font-semibold text-primary shadow-xs'
                      : 'font-medium text-muted-foreground hover:bg-card/60 hover:text-primary'
                  }`}
                >
                  <span>第 {day.day_number} 天</span>{' '}
                  {day.date && (
                    <span className="text-muted-foreground">
                      {formatDate(localItineraryDate(day.date))}
                    </span>
                  )}
                </a>
              );
            })}
          </div>
        </nav>
      )}
      <div className="mt-3 space-y-6">
        {days.map((day) => (
          <DayTimeline key={day.id} day={day} />
        ))}
      </div>
    </>
  );
}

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

  return (
    <div className="tripilot-readonly-itinerary">
      {/* 只读行程视图由会话的「查看行程」进入，返回目标是该会话的续聊态（去掉 readonly），
          而非根路径新建形态——后者会丢失当前会话上下文。 */}
      <header className="tripilot-itinerary-back sticky top-0 z-20 flex h-(--itinerary-back-height) items-center border-b border-border/80 bg-card/95 px-6 backdrop-blur-md max-md:border-border/60">
        <Link
          href={`/conversations/${id}`}
          className="-ml-2.5 inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-foreground/80 transition-colors hover:bg-secondary hover:text-primary max-md:min-h-12 max-md:font-semibold max-md:text-primary"
        >
          <ArrowLeft className="size-4" aria-hidden="true" /> 返回会话
        </Link>
      </header>

      <main className="tripilot-itinerary-content mx-auto max-w-[780px] px-6 pt-6 pb-28">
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
          <>
            <ItinerarySummary trip={trip} />
            <ItinerarySchedule key={trip.id} days={trip.days} />
          </>
        )}
      </main>
    </div>
  );
}
