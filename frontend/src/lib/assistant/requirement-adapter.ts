import type { ChatModelAdapter, ThreadMessage } from '@assistant-ui/react';
import { api } from '@/lib/api';
import { type ParsedRequirement, ApiError } from '@/types';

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
  /** 会话在后端已不存在(append 收到 404)时重建会话(清死 id 并回填新 id),可选。可异步。 */
  onConversationLost?: () => void | Promise<void>;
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
  if (!parsed.destination?.city?.trim()) missing.push('destination.city');
  if (!parsed.date_range?.start_date || !parsed.date_range?.end_date) {
    missing.push('date_range');
  }
  return missing;
}

/**
 * 可选信息（人数 / 偏好 / 预算）的待补项。
 * 必填齐全后仍可继续澄清，但用户可随时以自然语言确认并进入生成。
 */
const OPTIONAL_PROMPTS: Array<{ empty: (p: ParsedRequirement) => boolean; text: string }> = [
  { empty: (p) => p.travelers.length === 0, text: '几个人一起？' },
  {
    empty: (p) => p.preferences.interests.length === 0,
    text: '有没有特别喜欢的类型（美食 / 文化 / 自然）？',
  },
  { empty: (p) => !p.preferences.budget_level, text: '预算大概多少？' },
];

function getOptionalMissing(parsed: ParsedRequirement): string[] {
  return OPTIONAL_PROMPTS.filter((item) => item.empty(parsed)).map((item) => item.text);
}

const REQUIRED_PROMPTS: Record<string, string> = {
  'destination.city': '想去哪个城市？',
  date_range: '打算什么时候出发、玩几天？',
  'date_range.start': '打算什么时候出发、玩几天？',
  'date_range.end': '打算什么时候出发、玩几天？',
};

/** 待补信息以编号条目呈现（画布页 3 / D3）：Markdown 有序列表，非表单控件。 */
function buildNumberedPrompt(questions: string[]): string {
  return questions.map((text, index) => `${index + 1}. ${text}`).join('\n');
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
        return buildNumberedPrompt(missing.map((token) => REQUIRED_PROMPTS[token] ?? ''));
      }
      const optional = getOptionalMissing(parsed);
      if (optional.length > 0) {
        return `${buildNumberedPrompt(optional)}\n\n也可以直接回我「生成」，我按常规安排。`;
      }
      return `帮你确认一下：${summarizeRequirement(parsed)}。没问题就回我「可以」或「生成」，要改也直接说。`;
    }
  }
}

/**
 * 静默追加一条会话消息。写入失败仅记录、不阻断对话主流程(D7):
 * 极端情况下回放可能缺某轮,但记录优先于阻塞主流程。
 * 会话已不存在(后端 404,如被软删/库被重置)时回调 onConversationLost 重建会话,
 * 重建成功后用新 id 重试本消息一次,避免静默丢消息;重建失败则降级记录。
 */
async function appendMessage(
  getConversationId: () => string | null,
  role: 'user' | 'assistant',
  content: string,
  onConversationLost?: () => void | Promise<void>,
): Promise<void> {
  const id = getConversationId();
  if (!id) return;
  try {
    await api.conversations.append(id, role, content);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404 && onConversationLost) {
      // 会话在后端已不存在:先重建会话(组件层异步建新会话并回填 id),
      // 成功后用新 id 重试本消息一次,本轮用户/助手消息不丢。
      // 重建本身失败(如网络抖动)需静默降级,不可冒泡到 run 的 onError 把主流程打断。
      try {
        await onConversationLost();
      } catch {
        return;
      }
      const newId = getConversationId();
      if (newId && newId !== id) {
        try {
          await api.conversations.append(newId, role, content);
          return;
        } catch {
          // 重试仍失败:静默降级,不阻断主流程
        }
      }
      return;
    }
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
export function createRequirementAdapter(handlers: RequirementAdapterHandlers): ChatModelAdapter {
  return {
    async *run({ messages }) {
      const text = lastUserText(messages);
      const getConversationId = handlers.getConversationId ?? (() => null);
      const history = handlers.getHistory ? handlers.getHistory() : null;
      try {
        // 解析用户输入
        const parsed = await api.trips.parse({ text, history });
        handlers.onParsed(parsed);
        const streak = handlers.getOffTopicStreak ? handlers.getOffTopicStreak() : 0;

        // 解析成功后,先持久化用户本轮原始输入(D7)。每次 append 实时读 id:
        // onConversationLost 重建后会话 id 变化时,后续写入(含本轮重试)自动落到新会话。
        if (getConversationId()) {
          await appendMessage(getConversationId, 'user', text, handlers.onConversationLost);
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
            // 生成在后台进行，进度与方案由会话内联呈现（conversation-flow-ui）：
            // 此处只回一句「已收到、开始生成」，不声称已生成完毕。
            const reply = '好的，已收到需求，正在为你生成行程…';
            yield { content: [{ type: 'text', text: reply }] };
            if (getConversationId()) {
              await appendMessage(
                getConversationId,
                'assistant',
                reply,
                handlers.onConversationLost,
              );
            }
            return;
          }
        }

        const reply = buildAssistantMessage(parsed, streak);
        yield { content: [{ type: 'text', text: reply }] };
        if (getConversationId()) {
          await appendMessage(getConversationId, 'assistant', reply, handlers.onConversationLost);
        }
      } catch (error) {
        handlers.onError(error);
        yield {
          content: [{ type: 'text', text: '没能理解这段需求，换种说法试试。' }],
        };
      }
    },
  };
}
