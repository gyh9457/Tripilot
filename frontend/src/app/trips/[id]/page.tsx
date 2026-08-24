import Link from 'next/link';
import { Trip } from '@/types';
import { StatusBadge } from '@/components/trips/status-badge';
import { DayTimeline } from '@/components/trips/day-timeline';
import { formatDateRange, daysBetween } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { DeleteButton } from '@/components/trips/delete-button';
import { notFound } from 'next/navigation';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'https://localhost:8000/api/v1';

async function getTrip(id: string): Promise<Trip | null> {
  try {
    const res = await fetch(`${API_BASE}/trips/${id}`, {
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
    });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export default async function TripDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const trip = await getTrip(id);
  if (!trip) notFound();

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

      {/* 日时间线 */}
      <div className="space-y-8">
        {trip.days.map((day) => (
          <DayTimeline key={day.id} day={day} />
        ))}
      </div>
    </div>
  );
}
