import type { ChatModelAdapter, ThreadMessage } from '@assistant-ui/react';
import { api } from '@/lib/api';
import type { ConversationTurn, ParsedRequirement } from '@/types';

export interface RequirementAdapterHandlers {
  getConversationId: () => string | null | Promise<string | null>;
  onTurn: (turn: ConversationTurn) => void;
  onError: (error: unknown) => void;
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
export function createRequirementAdapter(handlers: RequirementAdapterHandlers): ChatModelAdapter {
  let pending: { conversationId: string; text: string; messageId: string } | null = null;
  return {
    async *run({ messages }) {
      const text = lastUserText(messages);
      const conversationId = await handlers.getConversationId();
      if (!conversationId) {
        handlers.onError(new Error('conversation is not ready'));
        yield { content: [{ type: 'text', text: '会话尚未就绪，请稍后重试。' }] };
        return;
      }
      const messageId = pending?.conversationId === conversationId && pending.text === text
        ? pending.messageId : crypto.randomUUID();
      try {
        let turn: ConversationTurn;
        try {
          turn = await api.conversations.turn(conversationId, messageId, text);
        } catch (error) {
          // fetch network failures have an ambiguous server outcome. Retry the same
          // turn ID so the backend can return the already persisted result.
          if (!(error instanceof TypeError)) throw error;
          turn = await api.conversations.turn(conversationId, messageId, text);
        }
        handlers.onTurn(turn);
        pending = null;
        yield { content: [{ type: 'text', text: turn.assistant_message.content }] };
      } catch (error) {
        pending = { conversationId, text, messageId };
        handlers.onError(error);
        yield { content: [{ type: 'text', text: '没能理解这段需求，换种说法试试。' }] };
      }
    },
  };
}
