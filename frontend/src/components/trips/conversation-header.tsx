import Link from 'next/link';
import { ChevronRight, Route } from 'lucide-react';
import {
  GenerationStatusChip,
  type GenerationChipState,
} from '@/components/trips/generation-status-chip';
import type { FlowState } from '@/lib/assistant/flow-state';
import { useNarrowViewport } from '@/lib/use-narrow-viewport';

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
  publishedDayCount = 0,
  revisionLabel,
}: {
  title: string;
  state: FlowState;
  conversationId: string | null;
  hasPublishedPlan?: boolean;
  publishedDayCount?: number;
  revisionLabel?: string;
}) {
  const narrow = useNarrowViewport();
  const chipState = CHIP_BY_STATE[state];

  const itineraryHref = (state === 'generated' || hasPublishedPlan) && conversationId
    ? `/conversations/${conversationId}?readonly=1`
    : null;

  return (
    <>
      <header
        data-testid="conversation-header"
        className="tripilot-conversation-header flex items-center gap-3 border-b border-border bg-background px-6 py-4 max-md:min-w-0 max-md:flex-wrap max-md:gap-x-2 max-md:gap-y-1"
      >
        <h1 className="text-xl font-bold text-foreground max-md:min-w-0 max-md:flex-1 max-md:truncate max-md:text-base">{title}</h1>
        {chipState && !narrow && <GenerationStatusChip state={chipState} />}
        {revisionLabel && <span className="text-sm text-muted-foreground max-md:order-last max-md:w-full max-md:truncate">正在修改{revisionLabel}</span>}
        {itineraryHref && !narrow && (
          <Link href={itineraryHref} className="ml-auto inline-flex h-10 shrink-0 items-center rounded-btn bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary-600">
            查看行程 →
          </Link>
        )}
      </header>
      {itineraryHref && narrow && (
        <section aria-label="行程摘要" className="mx-4 mt-3 flex min-h-16 shrink-0 items-center justify-between gap-2 rounded-2xl border bg-card p-2 shadow-sm">
          <div className="flex min-w-0 items-center gap-2.5 text-sm">
            <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary">
              <Route aria-hidden="true" className="size-5" />
            </div>
            <div className="min-w-0">
              <p className="font-semibold">已发布行程</p>
              {publishedDayCount > 0 && <p className="text-xs text-muted-foreground">共 {publishedDayCount} 天</p>}
            </div>
          </div>
          <Link href={itineraryHref} className="inline-flex min-h-11 shrink-0 items-center gap-1 rounded-xl bg-primary-soft px-2.5 text-sm font-semibold text-primary">
            查看行程 <ChevronRight aria-hidden="true" className="size-4" />
          </Link>
        </section>
      )}
    </>
  );
}
