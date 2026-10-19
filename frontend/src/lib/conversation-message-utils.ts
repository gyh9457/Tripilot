import type { ThreadMessageLike } from '@assistant-ui/react';
import type { ConversationMessage } from '@/types';

// Persisted message/trip timestamps from the API may omit the UTC suffix.
export function persistedUtcDate(value: string): Date {
  return new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : `${value}Z`);
}

export function firstUserMessageText(messages: ThreadMessageLike[]): string | undefined {
  const message = messages.find((item) => item.role === 'user');
  const content = message?.content;
  if (!content) return undefined;
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return undefined;

  return content
    .map((part) => {
      if (typeof part === 'string') return part;
      if (part && typeof part === 'object' && 'text' in part) {
        return (part as { text?: unknown }).text;
      }
      return '';
    })
    .filter((text): text is string => typeof text === 'string')
    .join('');
}

export function toThreadMessages(messages: ConversationMessage[]): ThreadMessageLike[] {
  return messages.map((message) => ({
    role: message.role,
    content: [{ type: 'text' as const, text: message.content }],
    id: message.id,
    createdAt: message.created_at ? persistedUtcDate(message.created_at) : undefined,
    metadata: { custom: { messageType: message.type ?? null } },
  }));
}

export function hasFailureMessage(messages: ConversationMessage[]): boolean {
  return messages.some((message) => message.type === 'GENERATION_FAILED');
}
