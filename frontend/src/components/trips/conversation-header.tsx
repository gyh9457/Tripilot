import Link from 'next/link';
import {
  GenerationStatusChip,
  type GenerationChipState,
} from '@/components/trips/generation-status-chip';
import type { FlowState } from '@/lib/assistant/flow-state';

/** 会话头部标题 → 状态标识的映射；空态不渲染本组件。 */
const CHIP_BY_STATE: Partial<Record<FlowState, GenerationChipState>> = {
  generating: 'generating',
  generated: 'generated',
  failed: 'failed',
};

/**
 * 会话头部（conversation-flow-ui）：标题 + 生成状态标识 + 「查看行程」入口。
 * 空态不渲染；「查看行程」仅在已生成时提供，进入该会话的只读行程视图。
 */
export function ConversationHeader({
  title,
  state,
  conversationId,
  hasPublishedPlan = false,
  revisionLabel,
}: {
  title: string;
  state: FlowState;
  conversationId: string | null;
  hasPublishedPlan?: boolean;
  revisionLabel?: string;
}) {
  const chipState = CHIP_BY_STATE[state];

  return (
    <header
      data-testid="conversation-header"
      className="flex items-center gap-3 border-b border-border bg-background px-6 py-4"
    >
      <h1 className="text-xl font-bold text-foreground">{title}</h1>
      {chipState && <GenerationStatusChip state={chipState} />}
      {revisionLabel && <span className="text-sm text-muted-foreground">正在修改{revisionLabel}</span>}
      {(state === 'generated' || hasPublishedPlan) && conversationId && (
        <Link
          href={`/conversations/${conversationId}?readonly=1`}
          className="ml-auto inline-flex h-10 items-center rounded-btn bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary-600"
        >
          查看行程 →
        </Link>
      )}
    </header>
  );
}
