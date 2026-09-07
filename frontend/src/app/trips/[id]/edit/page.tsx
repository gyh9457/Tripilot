'use client';

import { useParams, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import { Trip, TripStatus, ApiError } from '@/types';
import { StatusBadge } from '@/components/trips/status-badge';
import { DayTimeline } from '@/components/trips/day-timeline';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

// conversation-native-ui D3：状态收敛为两态，选择器不再提供旧枚举值。
const STATUS_OPTIONS: TripStatus[] = ['PLANNING', 'GENERATED'];

export default function EditTripPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [trip, setTrip] = useState<Trip | null>(null);
  const [status, setStatus] = useState<TripStatus>('PLANNING');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [fetching, setFetching] = useState(true);

  useEffect(() => {
    api.trips.get(id).then((t) => {
      setTrip(t);
      setStatus(t.status);
      setFetching(false);
    }).catch(() => {
      setError('加载行程失败');
      setFetching(false);
    });
  }, [id]);

  async function handleSave() {
    setError('');
    setLoading(true);
    try {
      await api.trips.update(id, { status });
      router.push(`/trips/${id}`);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '保存失败');
    } finally {
      setLoading(false);
    }
  }

  if (fetching) {
    return (
      <div className="flex items-center justify-center py-24">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
      </div>
    );
  }

  if (!trip) {
    return <p className="text-destructive">{error || '行程不存在'}</p>;
  }

  return (
    <div>
      <div className="mb-6 flex items-center justify-between">
        <Link href={`/trips/${id}`} className="text-sm text-muted-foreground hover:text-primary">
          ← 返回详情
        </Link>
        <Button onClick={handleSave} disabled={loading}>
          {loading ? '保存中...' : '保存'}
        </Button>
      </div>

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>
            编辑行程 · {trip.destination.city}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {error && (
            <div className="mb-4 rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</div>
          )}
          <div className="space-y-1.5">
            <Label>状态</Label>
            <div className="flex gap-2">
              {STATUS_OPTIONS.map((opt) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => setStatus(opt)}
                  className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                    status === opt
                      ? 'bg-primary text-primary-foreground border-primary'
                      : 'bg-background text-muted-foreground border-input hover:border-primary'
                  }`}
                >
                  <StatusBadge status={opt} />
                </button>
              ))}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* 天数只读展示 */}
      <div className="space-y-8">
        {trip.days.map((day) => (
          <DayTimeline key={day.id} day={day} />
        ))}
      </div>
    </div>
  );
}
