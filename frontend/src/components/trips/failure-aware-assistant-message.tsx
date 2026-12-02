'use client';

import type { ReactNode } from 'react';
import { MessagePrimitive, useAuiState } from '@assistant-ui/react';
import { GenerationFailureBubble } from '@/components/trips/generation-failure-bubble';

/**
 * 自定义 AssistantMessage 渲染（D4）：检测消息 metadata 中的 messageType，
 * 为 GENERATION_FAILED 渲染专用失败气泡与行内重试入口；其它仍走标准助手文本流。
 *
 * 复用库内 AssistantMessage 的复杂 layout 不易（vendored 文件未导出常量），
 * 故失败分支直接走专用气泡、成功/普通分支仅用 MessagePrimitive.Parts 渲染文本。
 * 任何未设置为 failed 的助手消息（含 LLM 流式回应）走 Parts 分支。
 */
export function FailureAwareAssistantMessage({
  children,
  onRetry,
  retrying,
  hideHistoricalFailure = false,
}: {
  children?: ReactNode;
  onRetry?: () => void;
  retrying?: boolean;
  hideHistoricalFailure?: boolean;
}) {
  const messageType = useAuiState(
    (s) =>
      (s.message.metadata as { custom?: { messageType?: string } } | null)?.custom?.messageType ??
      null,
  );
  const text = useAuiState((s) => {
    const parts = s.message.parts;
    if (!parts || parts.length === 0) return '';
    const first = parts[0];
    return first?.type === 'text' ? (first.text ?? '') : '';
  });
  const messageId = useAuiState((s) => s.message.id);
  const waitingForReply = useAuiState(
    (s) => s.message.status?.type === 'running' &&
      s.message.parts.every((part) => part.type === 'text' && !part.text.trim()),
  );

  if (messageType === 'GENERATION_FAILED') {
    if (hideHistoricalFailure) return null;
    return (
      <GenerationFailureBubble
        message={{ id: messageId, content: text }}
        retrying={retrying}
        onRetry={onRetry}
      />
    );
  }

  return (
    <MessagePrimitive.Root
      data-role="assistant"
      className="fade-in slide-in-from-bottom-1 animate-in relative -mb-7.5 pb-7.5 duration-150"
    >
      <div className="text-foreground px-2 leading-relaxed wrap-break-word">
        {waitingForReply && (
          <p role="status" className="text-sm text-muted-foreground">
            正在理解你的旅行需求…
          </p>
        )}
        <MessagePrimitive.Parts />
        {children}
      </div>
    </MessagePrimitive.Root>
  );
}
