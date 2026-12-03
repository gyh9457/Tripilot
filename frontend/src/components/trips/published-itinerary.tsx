'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useNarrowViewport } from '@/lib/use-narrow-viewport';
import type { ItineraryVersion, Trip } from '@/types';
import { PlanDaySection } from '@/components/trips/plan-day-section';

interface Props {
  tripId: string;
  versionId: string;
  initialTrip?: Trip;
  current: boolean;
}

export function PublishedItinerary(props: Props) {
  return <VersionContent key={`${props.tripId}:${props.versionId}`} {...props} />;
}

function VersionContent({ tripId, versionId, initialTrip, current }: Props) {
  const narrow = useNarrowViewport();
  const [snapshot, setSnapshot] = useState<ItineraryVersion['snapshot'] | null>(
    initialTrip?.current_version_id === versionId ? initialTrip : null,
  );
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (snapshot) return;
    const controller = new AbortController();
    api.trips.version(tripId, versionId, controller.signal).then(version => {
      if (controller.signal.aborted) return;
      if (version.id !== versionId || version.snapshot?.id !== tripId || !Array.isArray(version.snapshot.days)) {
        throw new Error('Invalid published itinerary');
      }
      setSnapshot(version.snapshot);
      setError(false);
    }).catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [snapshot, tripId, versionId, attempt]);

  if (narrow && current) return null;

  const content = <section data-testid="published-itinerary" data-version-id={versionId}
    aria-label={current ? '当前行程方案' : '历史行程方案'} className="flex flex-col gap-6 pb-6">
    <p className="text-xs text-muted-foreground">{current ? '当前方案' : '历史方案'}</p>
    {!snapshot ? error ? <p role="status">当时的方案暂时无法读取。<button type="button"
      className="ml-2 text-primary underline" onClick={() => { setError(false); setAttempt(value => value + 1); }}>重新读取方案</button></p>
      : <p role="status">正在读取当时的行程…</p>
      : <>
        <p className="text-[15px] font-medium text-foreground">好的，{snapshot.destination.city} {snapshot.days.length} 日行程已经生成好了：</p>
        {snapshot.days.map(day => <PlanDaySection key={day.id} day={day} />)}
      </>}
  </section>;

  return narrow ? (
    <details className="mb-4 rounded-lg border px-3">
      <summary className="min-h-11 cursor-pointer py-3 text-sm text-primary">查看历史方案</summary>
      {content}
    </details>
  ) : content;
}
