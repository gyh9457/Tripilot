'use client';

import Link from 'next/link';
import { AlertCircle, Luggage } from 'lucide-react';
import { Trip } from '@/types';
import { TripCard } from '@/components/trips/trip-card';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';

interface TripListProps {
  trips: Trip[];
  loading: boolean;
  error: Error | null;
  onRetry: () => void;
}

// ui-trips-list D3：单一条件分支，恰好渲染一种状态视图（loading/error/empty/data 不叠加）。
// 复用 components/ui 的 Button/Skeleton；空态/错误态无既有组件，内联极简实现（不引入新依赖）。
export function TripList({ trips, loading, error, onRetry }: TripListProps) {
  if (loading) {
    return (
      <div className="grid grid-cols-1 gap-x-8 gap-y-5 lg:grid-cols-2">
        {Array.from({ length: 6 }).map((_, i) => (
          <div
            key={i}
            className="overflow-hidden rounded-xl bg-card ring-1 ring-foreground/10"
          >
            <Skeleton className="h-32 rounded-none" />
            <div className="space-y-2 p-4">
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-3 w-1/2" />
              <Skeleton className="h-6 w-[72px] rounded-[13px]" />
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col items-center justify-center rounded-lg border border-dashed py-16">
        <AlertCircle className="mb-3 size-10 text-destructive" />
        <p className="text-muted-foreground">加载失败，请重试</p>
        <Button
          className="mt-4 h-10 rounded-[10px] bg-[#2B6EBB] text-[14px] font-medium text-white hover:bg-[#2B6EBB]/90"
          onClick={onRetry}
        >
          重试
        </Button>
      </div>
    );
  }

  if (trips.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-lg border border-dashed py-16">
        <Luggage className="mb-3 size-10 text-muted-foreground" />
        <p className="text-muted-foreground">还没有行程</p>
        <Link href="/trips/new" className="mt-4">
          <Button className="h-10 w-[208px] rounded-[10px] bg-[#2B6EBB] text-[14px] font-medium text-white hover:bg-[#2B6EBB]/90">
            ＋ 新建行程
          </Button>
        </Link>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-x-8 gap-y-5 lg:grid-cols-2">
      {trips.map((trip) => (
        <TripCard key={trip.id} trip={trip} />
      ))}
    </div>
  );
}
