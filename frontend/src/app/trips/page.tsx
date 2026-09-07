'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useMemo, useState } from 'react';
import { api } from '@/lib/api';
import { Trip } from '@/types';
import { TripList } from '@/components/trips/trip-list';
import {
  TripStatusTabs,
  type TripStatusFilter,
} from '@/components/trips/trip-status-tabs';

// app-sidebar-ui 1.1：筛选状态由地址栏驱动，仅认 PLANNING / GENERATED，
// 缺省与无法识别的值一律回退 ALL，使侧边栏导航与分享链接可复现同一视图。
function parseFilter(raw: string | null): TripStatusFilter {
  return raw === 'PLANNING' || raw === 'GENERATED' ? raw : 'ALL';
}

export default function TripsPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const filter = parseFilter(searchParams.get('filter'));

  const [trips, setTrips] = useState<Trip[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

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

  // app-sidebar-ui 1.2：以 replace 同步地址栏，不在历史里堆叠逐层筛选；
  // 切回「全部」时移除参数而非写入 filter=ALL。
  const handleFilterChange = (next: TripStatusFilter) => {
    const params = new URLSearchParams(searchParams.toString());
    if (next === 'ALL') {
      params.delete('filter');
    } else {
      params.set('filter', next);
    }
    const query = params.toString();
    router.replace(query ? `/trips?${query}` : '/trips');
  };

  // ui-trips-list D5：筛选为纯客户端行为，对已加载数据过滤，不触发新的列表请求。
  const visibleTrips = useMemo(
    () => (filter === 'ALL' ? trips : trips.filter((trip) => trip.status === filter)),
    [trips, filter],
  );

  return (
    <div>
      {/* ui-trips-list D4：标题对齐画布 3:103（18 / SemiBold / #1B1E21）；
          新建行程入口已从列表页移除，标题区不再呈现主按钮（入口移至侧边栏）。 */}
      <h1 className="font-['Noto_Sans_SC'] text-[18px] font-semibold text-[#1B1E21]">
        我的行程
      </h1>

      <div className="mt-2">
        <TripStatusTabs value={filter} onChange={handleFilterChange} />
      </div>

      <div className="mt-8">
        <TripList trips={visibleTrips} loading={loading} error={error} onRetry={load} />
      </div>
    </div>
  );
}
