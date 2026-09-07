import Link from 'next/link';
import { Trip } from '@/types';
import { StatusBadge } from '@/components/trips/status-badge';
import { formatDateRange, daysBetween } from '@/lib/utils';
import { Card, CardContent } from '@/components/ui/card';

export function TripCard({ trip }: { trip: Trip }) {
  const days = daysBetween(trip.date_range.start_date, trip.date_range.end_date);
  // 按状态分发跳转（spec：未完成→续聊会话；已完成→会话只读）。
  // 调整需确保 trip.conversation_id 已存在（后端必填，D3）。
  const conversationHref =
    trip.status === 'GENERATED'
      ? `/conversations/${trip.conversation_id}?readonly=1`
      : `/conversations/${trip.conversation_id}`;

  return (
    <Link href={conversationHref}>
      <Card className="transition-shadow hover:shadow-md">
        <CardContent className="p-4">
          <div className="flex items-start justify-between">
            <div>
              <h3 className="text-lg font-semibold">{trip.destination.city}</h3>
              <p className="text-sm text-muted-foreground">{trip.destination.country}</p>
            </div>
            <StatusBadge status={trip.status} />
          </div>
          <div className="mt-3 space-y-1">
            <p className="text-sm text-muted-foreground">
              {formatDateRange(trip.date_range.start_date, trip.date_range.end_date)}
              <span className="ml-2">· {days} 天</span>
            </p>
            {trip.preferences.interests.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {trip.preferences.interests.map((interest) => (
                  <span
                    key={interest}
                    className="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground"
                  >
                    {interest}
                  </span>
                ))}
              </div>
            )}
          </div>
        </CardContent>
      </Card>
    </Link>
  );
}
