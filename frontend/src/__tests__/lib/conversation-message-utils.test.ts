import { describe, expect, it, vi } from 'vitest';
import type { ConversationMessage } from '@/types';
import {
  firstUserMessageText,
  hasFailureMessage,
  toThreadMessages,
} from '@/lib/conversation-message-utils';

describe('conversation message utilities', () => {
  it('converts persisted messages into assistant-ui messages', () => {
    const messages = toThreadMessages([
      {
        id: 'message-1',
        role: 'assistant',
        content: '正在生成',
        type: 'GENERATION_FAILED',
        created_at: '2026-09-18T08:00:00Z',
      } as ConversationMessage,
    ]);

    expect(messages[0]).toMatchObject({
      id: 'message-1',
      role: 'assistant',
      content: [{ type: 'text', text: '正在生成' }],
      metadata: { custom: { messageType: 'GENERATION_FAILED' } },
    });
  });

  it('interprets naive persisted timestamps as UTC in a Shanghai browser', () => {
    vi.stubEnv('TZ', 'Asia/Shanghai');
    try {
      const messages = toThreadMessages([{ id: 'a', role: 'assistant', content: '接纳', created_at: '2026-10-16T00:00:01' } as ConversationMessage]);
      expect(messages[0].createdAt?.toISOString()).toBe('2026-10-16T00:00:01.000Z');
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it('finds the first user message and detects generation failures', () => {
    const messages = toThreadMessages([
      {
        id: 'a-1', role: 'assistant', content: '你好', created_at: '2026-09-18T08:00:00Z',
      } as ConversationMessage,
      {
        id: 'u-1', role: 'user', content: '东京五日游', created_at: '2026-09-18T08:00:01Z',
      } as ConversationMessage,
      {
        id: 'a-2',
        role: 'assistant',
        content: '生成失败',
        type: 'GENERATION_FAILED',
        created_at: '2026-09-18T08:00:02Z',
      } as ConversationMessage,
    ]);

    expect(firstUserMessageText(messages)).toBe('东京五日游');
    expect(
      hasFailureMessage([
        {
          id: 'a-2',
          role: 'assistant',
          content: '生成失败',
          type: 'GENERATION_FAILED',
        } as ConversationMessage,
      ]),
    ).toBe(true);
  });
});
