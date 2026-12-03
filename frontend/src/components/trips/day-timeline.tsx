import { Day } from '@/types';
import { TripItemCard } from '@/components/trips/trip-item-card';
import { formatFullDate } from '@/lib/utils';

function shortTime(time: string | null | undefined) {
  return time?.replace(/^(\d{1,2}:\d{2}):\d{2}(?:\.\d+)?$/, '$1');
}

export function DayTimeline({ day }: { day: Day }) {
  return (
    <section className="relative max-md:overflow-hidden max-md:rounded-2xl max-md:border max-md:bg-card max-md:shadow-sm">
      <div className="mb-4 flex items-center gap-3 max-md:mb-0 max-md:border-b max-md:bg-primary-soft/65 max-md:px-4 max-md:py-3">
        <div aria-hidden="true" className="flex h-8 w-8 items-center justify-center rounded-full bg-primary text-sm font-medium text-primary-foreground max-md:hidden">
          {day.day_number}
        </div>
        <h3 className="text-lg font-semibold max-md:flex max-md:flex-wrap max-md:items-baseline max-md:gap-x-3 max-md:text-base">
          <span className="hidden md:inline">Day {day.day_number}</span>
          <span className="md:hidden">第 {day.day_number} 天</span>
          {day.date && (
            <span className="ml-2 text-sm font-normal text-muted-foreground max-md:ml-0 max-md:text-xs">
              {formatFullDate(day.date)}
            </span>
          )}
        </h3>
      </div>
      <div className="ml-4 space-y-3 border-l-2 pl-6 max-md:ml-0 max-md:space-y-0 max-md:divide-y max-md:border-l-0 max-md:px-4">
        {day.items.map((item) => (
          <div key={item.id} className="relative max-md:grid max-md:grid-cols-[3.25rem_minmax(0,1fr)] max-md:items-start max-md:gap-2">
            <span className="absolute -left-[31px] top-3 hidden text-xs text-muted-foreground md:inline">
              {item.start_time || '--:--'}
            </span>
            <span className="pt-3 text-xs leading-5 whitespace-nowrap tabular-nums md:hidden">
              <span className={item.start_time ? 'font-semibold text-primary' : 'text-muted-foreground'}>
                {shortTime(item.start_time) || '—'}
              </span>
              {item.start_time && item.end_time && <span className="block text-muted-foreground">至 {shortTime(item.end_time)}</span>}
            </span>
            <TripItemCard item={item} timeline />
          </div>
        ))}
        {day.items.length === 0 && <p className="text-sm text-muted-foreground max-md:py-3">暂无安排</p>}
      </div>
    </section>
  );
}
