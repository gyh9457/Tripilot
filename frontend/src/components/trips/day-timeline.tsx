'use client';

import { useState } from 'react';
import type { Day } from '@/types';
import { TripItemCard } from '@/components/trips/trip-item-card';
import { resolveCoverSrc } from '@/lib/cover-image';
import { formatFullDate } from '@/lib/utils';

function shortTime(time: string | null | undefined) {
  return time?.replace(/^(\d{1,2}:\d{2}):\d{2}(?:\.\d+)?$/, '$1');
}

export function itineraryDayAnchor(dayId: string) {
  return `itinerary-day-${dayId}`;
}

// API dates are calendar dates. Keep their day when formatting in the browser's time zone.
export function localItineraryDate(date: string) {
  return `${date}T00:00:00`;
}

export function DayTimeline({ day }: { day: Day }) {
  const anchor = itineraryDayAnchor(day.id);
  const coverSrc = resolveCoverSrc(day.cover_image);
  return (
    <section
      id={anchor}
      tabIndex={-1}
      aria-labelledby={`${anchor}-title`}
      className="scroll-mt-[calc(var(--itinerary-back-height)+4rem)] overflow-hidden rounded-2xl border border-border/80 bg-card shadow-[0_2px_12px_-4px_rgba(27,30,33,0.06)]"
    >
      <div className="flex items-center justify-between gap-3 border-b border-border/60 bg-card px-5 py-4 max-md:px-4">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5">
          <span aria-hidden="true" className="shrink-0 rounded-lg bg-primary-soft px-2 py-1 text-[11px] font-semibold tracking-wider text-primary uppercase tabular-nums">
            Day {day.day_number}
          </span>
          <h3 id={`${anchor}-title`} className="relative text-base leading-snug font-semibold text-foreground max-md:text-[15px]">
            <span className={day.date ? 'sr-only' : undefined}>第 {day.day_number} 天</span>{' '}
            {day.date && (
              <time dateTime={day.date}>
                {formatFullDate(localItineraryDate(day.date))}
              </time>
            )}
          </h3>
        </div>
        <span className="shrink-0 text-xs whitespace-nowrap text-muted-foreground tabular-nums">{day.items.length} 站</span>
      </div>
      {coverSrc && <DayCover key={coverSrc} src={coverSrc} dayNumber={day.day_number} />}
      {day.items.length > 0 ? (
        <ol className="px-2 py-1 md:px-3">
          {day.items.map((item) => {
            const start = shortTime(item.start_time);
            const end = shortTime(item.end_time);
            return (
              <li
                key={item.id}
                className="group/stop grid grid-cols-[3.75rem_1rem_minmax(0,1fr)] gap-3 rounded-xl px-2 transition-colors hover:bg-background/60 max-md:grid-cols-[3.375rem_0.625rem_minmax(0,1fr)] max-md:gap-2"
              >
                <div className="pt-[1.125rem] text-xs leading-5 whitespace-nowrap text-muted-foreground tabular-nums">
                  {start && <div className="font-semibold text-foreground">{start}</div>}
                  {end && <div>至 {end}</div>}
                  {!start && !end && '灵活安排'}
                </div>
                <div aria-hidden="true" className="relative flex justify-center before:absolute before:inset-y-0 before:w-px before:bg-border/80 group-first/stop:before:top-7 group-last/stop:before:bottom-auto group-last/stop:before:h-7 group-only/stop:before:hidden">
                  <span className="relative mt-6 size-2 rounded-full bg-primary/35 ring-4 ring-card" />
                </div>
                <div className="min-w-0 py-4">
                  <TripItemCard item={item} />
                </div>
              </li>
            );
          })}
        </ol>
      ) : (
        <p className="px-5 py-3 text-sm text-muted-foreground max-md:px-4">暂无安排</p>
      )}
    </section>
  );
}

function DayCover({ src, dayNumber }: { src: string; dayNumber: number }) {
  const [failed, setFailed] = useState(false);
  if (failed) return null;

  return (
    <div className="px-5 pt-4 max-md:px-4">
      {/* eslint-disable-next-line @next/next/no-img-element -- 使用已校验的地图图源和 no-referrer 直接加载 */}
      <img
        src={src}
        alt={`第 ${dayNumber} 天封面`}
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className="h-44 w-full rounded-xl object-cover shadow-xs max-md:h-32"
      />
    </div>
  );
}
