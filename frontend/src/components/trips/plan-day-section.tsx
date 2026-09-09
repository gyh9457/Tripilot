import type { Day } from '@/types';
import { formatFullDate } from '@/lib/utils';

/**
 * 每日段落（conversation-flow-ui D5/D10）：画布形态的日程呈现——
 * 日标题 + 图片位 + 按时间排列的条目，与只读视图的 DayTimeline 互不干扰。
 *
 * 后端暂无图片字段，图片位一律静态占位（D10），不接图源、不发请求。
 */
export function PlanDaySection({
  day,
  highlightIds,
  width = 'full',
}: {
  day: Day;
  /** 本次相对上一版新增或调整的条目 id（D6）；为空集时不标注。 */
  highlightIds?: Set<string>;
  /** full = 内联方案（宽 720）；compact = 微调日卡片（宽 520）。 */
  width?: 'full' | 'compact';
}) {
  return (
    <section
      data-testid="plan-day-section"
      className={`flex flex-col gap-3 ${width === 'compact' ? 'max-w-[520px]' : 'max-w-[720px]'}`}
    >
      <h3 className="text-lg font-medium text-primary">
        Day {day.day_number}
        {day.date && (
          <span className="ml-2 text-sm font-normal text-muted-foreground">
            {formatFullDate(day.date)}
          </span>
        )}
      </h3>

      <div
        aria-label="图片占位"
        className="flex h-[120px] w-[360px] items-center justify-center rounded-md bg-secondary text-[13px] text-muted-foreground"
      >
        图片
      </div>

      <ol className="flex flex-col gap-2">
        {day.items.map((item) => {
          const highlighted = highlightIds?.has(item.id) ?? false;
          return (
            <li
              key={item.id}
              data-highlighted={highlighted || undefined}
              className={
                highlighted
                  ? 'text-[13px] font-bold text-primary'
                  : 'text-[13px] text-foreground'
              }
            >
              {item.start_time && (
                <span className="mr-2 text-muted-foreground">{item.start_time}</span>
              )}
              {item.name}
              {highlighted && <span className="ml-1">（新增）</span>}
              {item.description && (
                <span className="ml-2 text-muted-foreground">{item.description}</span>
              )}
            </li>
          );
        })}
        {day.items.length === 0 && (
          <li className="text-[13px] text-muted-foreground">暂无安排</li>
        )}
      </ol>
    </section>
  );
}
