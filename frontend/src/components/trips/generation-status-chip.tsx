import { cn } from '@/lib/utils';

/** 状态标识三态（D8）：生成中 / 已生成 / 生成失败。 */
export type GenerationChipState = 'generating' | 'generated' | 'failed';

const CHIP_TEXT: Record<GenerationChipState, string> = {
  generating: '生成中',
  generated: '已生成',
  failed: '生成失败',
};

export function GenerationStatusChip({
  state,
  className,
}: {
  state: GenerationChipState;
  className?: string;
}) {
  return (
    <span
      data-testid="generation-status-chip"
      data-state={state}
      className={cn(
        'inline-flex h-7 items-center gap-2 rounded-[14px] px-3 text-xs font-medium',
        state === 'failed'
          ? 'bg-destructive-soft text-destructive'
          : 'bg-primary-soft text-primary',
        className,
      )}
    >
      {state === 'generating' && (
        <span
          aria-hidden
          className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-primary"
        />
      )}
      {CHIP_TEXT[state]}
    </span>
  );
}
