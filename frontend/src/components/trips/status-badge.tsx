import { Badge } from '@/components/ui/badge';

const statusConfig: Record<string, { label: string; variant: 'default' | 'secondary' | 'outline' | 'destructive' }> = {
  generating: { label: '生成中', variant: 'secondary' },
  draft: { label: '草稿', variant: 'outline' },
  confirmed: { label: '已确认', variant: 'default' },
  archived: { label: '已归档', variant: 'secondary' },
  deleted: { label: '已删除', variant: 'destructive' },
  failed: { label: '生成失败', variant: 'destructive' },
};

export function StatusBadge({ status }: { status: string }) {
  const config = statusConfig[status] || { label: status, variant: 'outline' as const };
  return <Badge variant={config.variant}>{config.label}</Badge>;
}
