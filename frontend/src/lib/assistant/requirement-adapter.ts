import type { ChatModelAdapter, ThreadMessage } from '@assistant-ui/react';
import { api } from '@/lib/api';
import type { ParsedRequirement } from '@/types';

export interface RequirementAdapterHandlers {
  onParsed: (parsed: ParsedRequirement) => void;
  onError: (error: unknown) => void;
  /** 读取当前连续离题轮次(用于 off_topic 文案的渐进式升级),可选。 */
  getOffTopicStreak?: () => number;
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
 * 依意图信号选择助手回复文本(替换原先硬编码的"已为你解析需求"):
 * - planning: 正常解析确认,引导补全摘要
 * - inquiry: 旅行相关咨询,引导转向排行程
 * - off_topic: 与旅行无关,依连续离题轮次渐进式回应(首轮软引导,连续两轮起才声明边界)
 */
function buildAssistantMessage(
  parsed: ParsedRequirement,
  offTopicStreak: number,
): string {
  switch (parsed.intent) {
    case 'inquiry':
      return '我专注旅行规划。如果你想去,告诉我目的地和日期,我可以帮你排一段行程。';
    case 'off_topic':
      if (offTopicStreak >= 2) {
        return '我是旅行规划助手,只处理与出行、行程相关的问题。需要我帮你规划一段行程吗?';
      }
      return '我专注旅行规划。如果你要出行,告诉我目的地和日期,我来帮你安排。';
    case 'planning':
    default:
      return '已为你解析需求,请确认下方摘要后生成行程。';
  }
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
        const streak = handlers.getOffTopicStreak ? handlers.getOffTopicStreak() : 0;
        yield {
          content: [
            { type: 'text', text: buildAssistantMessage(parsed, streak) },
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
