// frontend/src/components/layout/conversation-list-item.tsx
'use client';

import Link from 'next/link';
import { formatListDate } from '@/lib/conversations';

interface ConversationListItemProps {
  id: string;
  title: string;
  updatedAt: string;
  selected: boolean;
  hasTrip: boolean;
}

// conversation-list-ui：列表项视觉与「已生成行程」标记。
// 普通态标题 14px Noto SC + 时间 12px 次要色；选中态浅主色底 + 主色字。
export function ConversationListItem({
  id,
  title,
  updatedAt,
  selected,
  hasTrip,
}: ConversationListItemProps) {
  return (
    <Link
      href={`/conversations/${id}`}
      onClick={(e) => {
        // 已在当前会话（selected）：点击不得触发导航/重载，保持右侧视图不动。
        // 例外：只读回放态（?readonly=1）下，列表项 href 不含 readonly，点击即返回续聊态，
        // 必须放行——否则从「查看行程」进入后点当前会话无反应，出不去只读。
        // 在事件回调内读 location，避开 useSearchParams 的 Suspense 边界要求（侧边栏无该边界）。
        if (selected && !window.location.search.includes('readonly=1')) {
          e.preventDefault();
        }
      }}
      aria-current={selected ? 'page' : undefined}
      className={`flex items-center justify-between gap-2 rounded-sm px-3 py-2 text-[14px] font-sans transition-colors ${
        selected ? 'bg-primary-soft text-primary' : 'text-foreground hover:bg-muted'
      }`}
    >
      <div className="min-w-0">
        <div className="truncate">{title}</div>
        <div className="text-[12px] text-muted-foreground">{formatListDate(updatedAt)}</div>
      </div>
      {hasTrip && (
        <span className="shrink-0 rounded-full bg-primary-soft px-2 py-0.5 text-[12px] text-primary">
          已生成行程
        </span>
      )}
    </Link>
  );
}
