import type { ChatModelAdapter, ThreadMessage } from '@assistant-ui/react';
import { api } from '@/lib/api';
import type { ParsedRequirement } from '@/types';

export interface RequirementAdapterHandlers {
  onParsed: (parsed: ParsedRequirement) => void;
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

/**
 * 单轮解析适配器:将用户消息桥接到既有解析接口,把返回的 ParsedRequirement
 * 经回调交给 UI 渲染为可编辑摘要。每条用户消息触发一次 request/response,
 * 不维护多轮会话状态;后续 multi-turn-refinement 接入真实对话运行时时可原地替换。
 */
export function createRequirementAdapter(
  handlers: RequirementAdapterHandlers,
): ChatModelAdapter {
  return {
    async *run({ messages }) {
      const text = lastUserText(messages);
      try {
        const parsed = await api.trips.parse({ text });
        handlers.onParsed(parsed);
        yield {
          content: [
            { type: 'text', text: '已为你解析需求,请确认下方摘要后生成行程。' },
          ],
        };
      } catch (error) {
        handlers.onError(error);
        yield {
          content: [
            { type: 'text', text: '没能理解这段需求,换种说法试试。' },
          ],
        };
      }
    },
  };
}
