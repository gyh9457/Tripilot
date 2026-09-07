import { Badge } from '@/components/ui/badge';
import { TripStatus } from '@/types';

// conversation-native-ui D3：行程状态收敛为两态 PLANNING/GENERATED。
const statusConfig: Record<TripStatus, { label: string; variant: 'default' | 'secondary' | 'outline' | 'destructive' }> = {
  PLANNING: { label: '规划中', variant: 'secondary' },
  GENERATED: { label: '已生成', variant: 'default' },
};

export function StatusBadge({ status }: { status: TripStatus }) {
  const config = statusConfig[status] ?? { label: status, variant: 'outline' as const };
  return <Badge variant={config.variant}>{config.label}</Badge>;
}
