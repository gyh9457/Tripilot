'use client';

import { generationFailureMessage } from '@/lib/access-errors';
import { ConversationMessage } from '@/types';

// 语义色（conversation-native-ui D4）：浅红底 + 错误红字，沿用画布错误态令牌。
const FAILURE_BG = 'var(--destructive-soft)';
const FAILURE_TEXT = 'var(--destructive)';

/**
 * 生成失败的对话式呈现（D4）：沿用对话骨架渲染为助手气泡，不弹独立错误卡。
 * 铁律「不堆交互控件」：气泡内至多一个行内「重试生成」文本按钮。
 * 只读场景（已完成行程回放）不传 onRetry，只呈现不提供补救入口。
 */
export function GenerationFailureBubble({
  message,
  retrying = false,
  onRetry,
}: {
  message: Pick<ConversationMessage, 'id' | 'content'>;
  retrying?: boolean;
  onRetry?: () => void;
}) {
  const failure = generationFailureMessage(message.content);
  return (
    <div
      data-testid="generation-failure-bubble"
      className="rounded-2xl px-4 py-3 text-sm"
      style={{ backgroundColor: FAILURE_BG, color: FAILURE_TEXT }}
    >
      <span className="rounded-full bg-white/70 px-2 py-0.5 text-xs font-medium">生成失败</span>
      <p
        data-testid={failure.resetAt ? 'quota-recovery-time' : undefined}
        className="mt-2 whitespace-pre-wrap"
      >
        {failure.text}
      </p>
      {onRetry && (
        // 单个行内文本按钮（D4 唯一的交互控件例外）
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying}
          className="mt-2 text-xs underline disabled:opacity-50"
        >
          {retrying ? '正在重新生成…' : '重试生成'}
        </button>
      )}
    </div>
  );
}
