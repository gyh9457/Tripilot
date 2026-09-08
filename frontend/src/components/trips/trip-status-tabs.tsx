'use client';

import { TripStatus } from '@/types';

// ui-trips-list D5：状态筛选标签（画布 3:104–3:109）。
// 「已收藏」因后端无收藏字段暂不实现，仅三标签。
export type TripStatusFilter = 'ALL' | TripStatus;

const TABS: { value: TripStatusFilter; label: string; width: string }[] = [
  { value: 'ALL', label: '全部', width: 'w-[64px]' },
  { value: 'PLANNING', label: '规划中', width: 'w-[80px]' },
  { value: 'GENERATED', label: '已生成', width: 'w-[80px]' },
];

export function TripStatusTabs({
  value,
  onChange,
}: {
  value: TripStatusFilter;
  onChange: (next: TripStatusFilter) => void;
}) {
  return (
    <div className="flex items-center gap-4">
      {TABS.map((tab) => {
        const active = tab.value === value;
        return (
          <button
            key={tab.value}
            type="button"
            onClick={() => onChange(tab.value)}
            aria-pressed={active}
            className={`flex ${tab.width} h-[26px] items-center justify-center rounded-[13px] font-sans text-[13px] ${
              active
                ? 'bg-primary-soft font-medium text-primary'
                : 'bg-muted font-normal text-muted-foreground'
            }`}
          >
            {tab.label}
          </button>
        );
      })}
    </div>
  );
}
