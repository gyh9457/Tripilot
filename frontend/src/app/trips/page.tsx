'use client';

import { useEffect, useMemo, useState } from 'react';
import { api } from '@/lib/api';
import { Trip } from '@/types';
import { TripList } from '@/components/trips/trip-list';
import {
  TripStatusTabs,
  type TripStatusFilter,
} from '@/components/trips/trip-status-tabs';

export default function TripsPage() {
  const [trips, setTrips] = useState<Trip[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [filter, setFilter] = useState<TripStatusFilter>('ALL');

  const load = () => {
    setLoading(true);
    setError(null);
    api.trips
      .list()
      .then(setTrips)
      .catch((e) => setError(e instanceof Error ? e : new Error('加载失败')))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  // ui-trips-list D5：筛选为纯客户端行为，对已加载数据过滤，不触发新的列表请求。
  const visibleTrips = useMemo(
    () => (filter === 'ALL' ? trips : trips.filter((trip) => trip.status === filter)),
    [trips, filter],
  );

  return (
    <div>
      {/* ui-trips-list D4：标题对齐画布 3:103（18 / SemiBold / #1B1E21）；
          新建行程入口已从列表页移除，标题区不再呈现主按钮。 */}
      <h1 className="font-['Noto_Sans_SC'] text-[18px] font-semibold text-[#1B1E21]">
        我的行程
      </h1>

      <div className="mt-2">
        <TripStatusTabs value={filter} onChange={setFilter} />
      </div>

      <div className="mt-8">
        <TripList trips={visibleTrips} loading={loading} error={error} onRetry={load} />
      </div>
    </div>
  );
}
