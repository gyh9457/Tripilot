import Link from 'next/link';
import { Trip } from '@/types';
import { StatusBadge } from '@/components/trips/status-badge';
import { DeleteButton } from '@/components/trips/delete-button';
import { formatDateRange, daysBetween } from '@/lib/utils';
import { Card, CardContent } from '@/components/ui/card';

export function TripCard({ trip }: { trip: Trip }) {
  const days = daysBetween(trip.date_range.start_date, trip.date_range.end_date);
  const nights = Math.max(days - 1, 0);
  // ui-trips-list D7：封面文字由既有字段派生（城市 + 首个兴趣），不臆造数据；
  // 画布的「预算金额」因后端无金额字段，本卡片不呈现。
  const interest = trip.preferences.interests[0];
  const coverText = interest ? `${trip.destination.city} · ${interest}` : trip.destination.city;
  // 按状态分发跳转（spec：未完成→续聊会话；已完成→会话只读）。
  // 调整需确保 trip.conversation_id 已存在（后端必填，D3）。
  const conversationHref =
    trip.status === 'GENERATED'
      ? `/conversations/${trip.conversation_id}?readonly=1`
      : `/conversations/${trip.conversation_id}`;

  return (
    <div className="group relative">
      <Link href={conversationHref}>
        {/* ui-trips-list D4/D6：白底圆角 16（画布 3:114） */}
        <Card className="overflow-hidden rounded-xl bg-white transition-shadow hover:shadow-md">
          {/* 封面区：高 150、圆角 12、距卡片四边 16（画布 3:115）；Trip 无封面字段，用品牌渐变占位 */}
          <div className="m-4 flex h-[150px] items-end rounded-md bg-gradient-to-br from-primary to-primary-600 p-4">
            {/* 封面文字：18 / SemiBold / 白色（画布 3:116） */}
            <span className="font-sans text-[18px] font-semibold text-white">
              {coverText}
            </span>
          </div>

          <CardContent className="px-6 pb-6 pt-4">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                {/* 标题：16 / SemiBold / 文本主色（画布 3:117） */}
                <h3 className="truncate font-sans text-[16px] font-semibold text-foreground">
                  {trip.destination.city}
                </h3>
                {/* 信息：13 / Regular / 次要文本，日期区间 + N天N-1晚（画布 3:118） */}
                <p className="mt-1 truncate font-sans text-[13px] font-normal text-muted-foreground">
                  {formatDateRange(trip.date_range.start_date, trip.date_range.end_date)}
                  <span className="ml-2">
                    · {days}天{nights}晚
                  </span>
                </p>
              </div>
              <StatusBadge status={trip.status} />
            </div>
          </CardContent>
        </Card>
      </Link>

      {/* G5（D6）：卡片悬浮删除入口，不进详情页；hover 显隐，触屏可常驻点击 */}
      <div className="absolute right-4 top-4 z-10 opacity-0 transition-opacity group-hover:opacity-100">
        <DeleteButton tripId={trip.id} />
      </div>
    </div>
  );
}
