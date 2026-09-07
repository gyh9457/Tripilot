import { Badge } from '@/components/ui/badge';
import { TripStatus } from '@/types';

// ui-trips-list D4：状态标签对齐设计稿（节点 3:120 等）——浅蓝高亮底 #E8F0FB + 主色文字 #2C6ECB，
// 72×26 / r13 / 12px Medium（覆盖 Badge 默认内边距，避免与固定宽高冲突）。
const statusConfig: Record<TripStatus, { label: string }> = {
  PLANNING: { label: '规划中' },
  GENERATED: { label: '已生成' },
};

export function StatusBadge({ status }: { status: TripStatus }) {
  const config = statusConfig[status] ?? { label: status };
  return (
    <Badge className="h-[26px] w-[72px] justify-center rounded-[13px] bg-[#E8F0FB] px-0 py-0 text-[12px] font-medium text-[#2C6ECB]">
      {config.label}
    </Badge>
  );
}
