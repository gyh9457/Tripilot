import { Day } from '@/types';
import { TripItemCard } from '@/components/trips/trip-item-card';
import { formatFullDate } from '@/lib/utils';

export function DayTimeline({ day }: { day: Day }) {
  return (
    <div className="relative">
      <div className="mb-4 flex items-center gap-3">
        <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary text-sm font-medium text-primary-foreground">
          {day.day_number}
        </div>
        <h3 className="text-lg font-semibold">
          Day {day.day_number}
          {day.date && (
            <span className="ml-2 text-sm font-normal text-muted-foreground">
              {formatFullDate(day.date)}
            </span>
          )}
        </h3>
      </div>
      <div className="ml-4 border-l-2 pl-6 space-y-3">
        {day.items.map((item) => (
          <div key={item.id} className="relative">
            <span className="absolute -left-[31px] top-3 text-xs text-muted-foreground">
              {item.start_time || '--:--'}
            </span>
            <TripItemCard item={item} />
          </div>
        ))}
        {day.items.length === 0 && (
          <p className="text-sm text-muted-foreground">暂无安排</p>
        )}
      </div>
    </div>
  );
}
