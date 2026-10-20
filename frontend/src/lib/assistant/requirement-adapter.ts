import type { ChatModelAdapter, ThreadMessage } from '@assistant-ui/react';
import { accessErrorMessage } from '@/lib/access-errors';
import { api } from '@/lib/api';
import { preserveOperationId, recoverOperation, submitOperation } from '@/lib/operation-recovery';
import { cancelOperation, cancellationPending, waitForCancellation, abandonDispatch, releaseExecution } from '@/lib/operation-cancellation';
import type { ConversationTurn, ParsedRequirement } from '@/types';

export interface RequirementAdapterHandlers {
  getConversationId: () => string | null | Promise<string | null>;
  onTurn: (turn: ConversationTurn) => void;
  onError: (error: unknown, text: string) => void;
  onOperation?: (operationId: string) => void;
  submission?: () => { operationId: string; epoch: string } | null;
  epoch?: () => string;
  pendingTurn?: { current: { conversationId: string; text: string; messageId: string } | null };
}

function lastUserText(messages: readonly ThreadMessage[]): string {
  for (let i = messages.length - 1; i >= 0; i--) {
    const message = messages[i];
    if (message.role !== 'user') continue;
    return (message.content as Array<{ type: string; text?: string }>)
      .filter((part) => part.type === 'text')
      .map((part) => part.text ?? '')
      .join('\n')
      .trim();
  }
  return '';
}

export function getMissingTokens(parsed: ParsedRequirement): string[] {
  const missing: string[] = [];
  if (!parsed.destination?.city?.trim()) missing.push('destination.city');
  if (!parsed.date_range?.start_date || !parsed.date_range?.end_date) missing.push('date_range');
  return missing;
}

/** The server owns persistence, context, parsing, reply, and generation for each turn. */
export function createRequirementAdapter(handlers: RequirementAdapterHandlers) {
  let pending: { conversationId: string; text: string; messageId: string } | null = null;
  return {
    async *run({ messages, abortSignal }) {
      const submission = handlers.submission?.();
      const startedEpoch = submission?.epoch ?? handlers.epoch?.();
      const text = lastUserText(messages);
      const conversationId = await handlers.getConversationId();
      if (abortSignal?.aborted || (startedEpoch !== undefined && startedEpoch !== handlers.epoch?.())) {
        if (conversationId && submission) abandonDispatch(conversationId, submission.operationId);
        return;
      }
      if (!conversationId) {
        handlers.onError(new Error('conversation is not ready'), text);
        yield { content: [{ type: 'text', text: '会话尚未就绪，请稍后重试。' }] };
        return;
      }
      const previous = handlers.pendingTurn?.current ?? pending;
      const messageId =
        previous?.conversationId === conversationId && previous.text === text
          ? previous.messageId
          : submission?.operationId ?? crypto.randomUUID();
      let stopped = false;
      let submitted = false;
      let finishStop!: () => void;
      const stopResult = new Promise<null>((resolve) => { finishStop = () => resolve(null); });
      const stop = () => {
        stopped = true;
        pending = null;
        if (handlers.pendingTurn) handlers.pendingTurn.current = null;
        finishStop();
      };
      try {
        if (startedEpoch !== undefined && startedEpoch !== handlers.epoch?.()) {
          abandonDispatch(conversationId, messageId);
          return;
        }
        if (!await waitForCancellation(conversationId, abortSignal)) return;
        if (abortSignal?.aborted) { abandonDispatch(conversationId, messageId); return; }
        if (startedEpoch !== undefined && startedEpoch !== handlers.epoch?.()) {
          abandonDispatch(conversationId, messageId);
          return;
        }
        handlers.onOperation?.(messageId);
        abortSignal?.addEventListener('abort', stop, { once: true });
        const recoverPending = previous?.conversationId === conversationId && previous.text === text;
        submitted = true;
        const response = (recoverPending ? recoverOperation : submitOperation)(
          messageId,
          () => api.conversations.turn(conversationId, messageId, text),
          api.operations.get,
        );
        // Keep admission alive even when the UI stops; cancellation owns cleanup.
        void response.finally(() => {
          if (stopped && cancellationPending(conversationId) === messageId) {
            void cancelOperation(conversationId, messageId).then(() => waitForCancellation(conversationId)).catch(() => {});
          }
        }).catch(() => {});
        const turn = await Promise.race([response, stopResult]);
        if (!turn || stopped || abortSignal?.aborted) return;
        if (!turn.trip || turn.revision?.state === 'clarification') releaseExecution(conversationId, messageId);
        handlers.onTurn(turn);
        pending = null;
        if (handlers.pendingTurn) handlers.pendingTurn.current = null;
        yield { content: [{ type: 'text', text: turn.assistant_message.content }] };
      } catch (error) {
        if (stopped || abortSignal?.aborted) {
          if (!submitted) abandonDispatch(conversationId, messageId);
          return;
        }
        pending = preserveOperationId(error) ? { conversationId, text, messageId } : null;
        if (handlers.pendingTurn) handlers.pendingTurn.current = pending;
        if (!preserveOperationId(error)) releaseExecution(conversationId, messageId);
        handlers.onError(error, text);
        yield { content: [{ type: 'text', text: accessErrorMessage(error) }] };
      } finally {
        abortSignal?.removeEventListener('abort', stop);
      }
    },
  } satisfies ChatModelAdapter;
}
