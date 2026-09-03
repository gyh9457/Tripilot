import type { ChatModelAdapter, ThreadMessage } from '@assistant-ui/react';
import { api } from '@/lib/api';
import type { ParsedRequirement } from '@/types';

export interface RequirementAdapterHandlers {
  onParsed: (parsed: ParsedRequirement) => void;
  onError: (error: unknown) => void;
  /** 读取当前连续离题轮次(用于 off_topic 文案的渐进式升级),可选。 */
  getOffTopicStreak?: () => number;
  /** 读取当前累积需求(多轮透传给后端合并),可选。 */
  getHistory?: () => ParsedRequirement | null;
  /** confirm 时由组件层执行创建,返回创建结果或 null。 */
  onConfirmRequested?: (parsed: ParsedRequirement) => Promise<{ id: string } | null>;
  /** 返回当前会话 id(用于把对话消息持久化到会话);无会话时返回 null,可选。 */
  getConversationId?: () => string | null;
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
 * 缺失项由当前字段值推导,而非复用 `/parse` 返回的 `missing_required` 快照:
 * 后者是解析时刻的快照,用户补全后不会更新,会导致"补全了但仍禁用"。
 */
export function getMissingTokens(parsed: ParsedRequirement): string[] {
  const missing: string[] = [];
  if (!parsed.destination?.city?.trim()) missing.push('destination');
  if (!parsed.date_range?.start_date || !parsed.date_range?.end_date) {
    missing.push('date_range');
  }
  return missing;
}

function missingLabel(token: string): string {
  if (token === 'destination') return '目的地';
  if (token === 'date_range') return '日期';
  return token;
}

const BUDGET_LABELS: Record<string, string> = {
  budget: '经济',
  medium: '中等',
  luxury: '高端',
};

function summarizeRequirement(parsed: ParsedRequirement): string {
  const parts: string[] = [];
  if (parsed.destination?.city) {
    parts.push(`目的地 ${parsed.destination.city}`);
  }
  if (parsed.date_range?.start_date && parsed.date_range?.end_date) {
    const start = new Date(parsed.date_range.start_date);
    const end = new Date(parsed.date_range.end_date);
    const days = Math.round((end.getTime() - start.getTime()) / 86_400_000) + 1;
    parts.push(`${parsed.date_range.start_date} 至 ${parsed.date_range.end_date}（${days} 天）`);
  }
  if (parsed.preferences.interests.length) {
    parts.push(`偏好 ${parsed.preferences.interests.join('、')}`);
  }
  if (parsed.preferences.budget_level) {
    parts.push(
      `预算 ${BUDGET_LABELS[parsed.preferences.budget_level] ?? parsed.preferences.budget_level}`,
    );
  }
  if (parsed.travelers.length) {
    parts.push(`同行 ${parsed.travelers.join('、')}`);
  }
  return parts.join('，');
}

function buildAssistantMessage(parsed: ParsedRequirement, offTopicStreak: number): string {
  switch (parsed.intent) {
    case 'inquiry':
      return '我专注旅行规划。如果你想去，告诉我目的地和日期，我可以帮你排一段行程。';
    case 'off_topic':
      if (offTopicStreak >= 2) {
        return '我是旅行规划助手，只处理与出行、行程相关的问题。需要我帮你规划一段行程吗？';
      }
      return '我专注旅行规划。如果你要出行，告诉我目的地和日期，我来帮你安排。';
    case 'planning':
    default: {
      const missing = getMissingTokens(parsed);
      if (missing.length > 0) {
        const labels = missing.map(missingLabel).join('、');
        return `还差这些信息：${labels}。你可以继续补充，比如「9月中旬出发」「玩5天」「2大1小」。`;
      }
      return `帮你确认一下：${summarizeRequirement(parsed)}。没问题就回我「可以」或「生成」，要改也直接说。`;
    }
  }
}

/**
 * 静默追加一条会话消息。写入失败仅记录、不阻断对话主流程(D7):
 * 极端情况下回放可能缺某轮,但记录优先于阻塞主流程。
 */
async function appendMessage(
  conversationId: string,
  role: 'user' | 'assistant',
  content: string,
): Promise<void> {
  try {
    await api.conversations.append(conversationId, role, content);
  } catch (err) {
    console.error('[requirement-adapter] 会话消息写入失败', err);
  }
}

/**
 * 多轮对话式适配器:将用户消息桥接到解析接口(携带历史累积需求),
 * 把返回的合并后 ParsedRequirement 经回调交给 UI;confirm 且信息完整时
 * 经 onConfirmRequested 通知组件层生成行程。每条消息触发一次 request/response。
 *
 * 对话消息持久化(D7):解析成功后先追加用户原始输入,确定 AI 回复文本后再追加
 * 助手回复;无 conversationId 时整体跳过写入,写入失败静默降级。
 */
export function createRequirementAdapter(
  handlers: RequirementAdapterHandlers,
): ChatModelAdapter {
  return {
    async *run({ messages }) {
      const text = lastUserText(messages);
      const conversationId = handlers.getConversationId?.() ?? null;
      const history = handlers.getHistory ? handlers.getHistory() : null;
      try {
        const parsed = await api.trips.parse({ text, history });
        handlers.onParsed(parsed);
        const streak = handlers.getOffTopicStreak ? handlers.getOffTopicStreak() : 0;

        // 解析成功后,先持久化用户本轮原始输入(D7)
        if (conversationId) {
          await appendMessage(conversationId, 'user', text);
        }

        const complete = getMissingTokens(parsed).length === 0;
        if (
          parsed.intent === 'planning' &&
          parsed.action === 'confirm' &&
          complete &&
          handlers.onConfirmRequested
        ) {
          const trip = await handlers.onConfirmRequested(parsed);
          if (trip) {
            const reply = '行程已生成，摘要在下方，点开可查看完整行程。';
            yield { content: [{ type: 'text', text: reply }] };
            if (conversationId) {
              await appendMessage(conversationId, 'assistant', reply);
            }
            return;
          }
        }

        const reply = buildAssistantMessage(parsed, streak);
        yield { content: [{ type: 'text', text: reply }] };
        if (conversationId) {
          await appendMessage(conversationId, 'assistant', reply);
        }
      } catch (error) {
        handlers.onError(error);
        yield {
          content: [
            { type: 'text', text: '没能理解这段需求，换种说法试试。' },
          ],
        };
      }
    },
  };
}
