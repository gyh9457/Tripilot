'use client';

import { useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  AssistantRuntimeProvider,
  ThreadPrimitive,
  useLocalRuntime,
} from '@assistant-ui/react';
import { Thread } from '@/components/assistant-ui/elements/thread.aui';
import { api } from '@/lib/api';
import { ApiError, CreateTripRequest, ParsedRequirement } from '@/types';
import { createRequirementAdapter } from '@/lib/assistant/requirement-adapter';

const SCENARIO_SUGGESTIONS = [
  { text: '亲子出游', prompt: '带娃去上海玩两天，轻松一点，多去儿童友好景点' },
  { text: '蜜月旅行', prompt: '和伴侣去三亚度蜜月，浪漫安静，预算充足' },
  { text: '商务出差', prompt: '去北京出差三天，靠近国贸，高效紧凑' },
  { text: '背包穷游', prompt: '一个人背包去成都玩一周，预算经济，吃遍小吃' },
];

const OFF_TOPIC_SOFT_GUIDE = '我专注旅行规划。如果你要出行，告诉我目的地和日期，我来帮你安排。';
const OFF_TOPIC_BOUNDARY = '我是旅行规划助手，只处理与出行、行程相关的问题。需要我帮你规划一段行程吗？';

function ConversationWelcome() {
  return (
    <div className="aui-thread-welcome-root mb-6 flex flex-col items-center px-4 text-center">
      <h1 className="aui-thread-welcome-message-inner fade-in slide-in-from-bottom-1 animate-in fill-mode-both text-2xl font-medium tracking-tight duration-200">
        告诉我你的旅行想法，我来帮你规划。
      </h1>
      <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
        {SCENARIO_SUGGESTIONS.map((suggestion) => (
          <ThreadPrimitive.Suggestion
            key={suggestion.text}
            prompt={suggestion.prompt}
            send
            className="aui-thread-welcome-suggestion rounded-full border px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:border-primary hover:text-foreground"
          >
            {suggestion.text}
          </ThreadPrimitive.Suggestion>
        ))}
      </div>
    </div>
  );
}

interface CreatedTrip {
  id: string;
  summary: string;
}

export function ConversationInput() {
  const router = useRouter();
  const [parsed, setParsed] = useState<ParsedRequirement | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [offTopicNotice, setOffTopicNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [createdTrip, setCreatedTrip] = useState<CreatedTrip | null>(null);
  // 连续离题轮次,用 ref 以便适配器在同一次 run 内同步读取(状态更新在该 tick 不可见)
  const offTopicStreakRef = useRef(0);
  // 累积需求的最新值,用 ref 供适配器透传历史(异步生成器闭包捕获的是旧 state)
  const parsedRef = useRef<ParsedRequirement | null>(null);

  const adapter = useMemo(
    () =>
      createRequirementAdapter({
        onParsed: (next) => {
          setParseError(null);
          if (next.intent === 'off_topic') {
            offTopicStreakRef.current += 1;
            setOffTopicNotice(
              offTopicStreakRef.current >= 2 ? OFF_TOPIC_BOUNDARY : OFF_TOPIC_SOFT_GUIDE,
            );
          } else {
            offTopicStreakRef.current = 0;
            setOffTopicNotice(null);
          }
          parsedRef.current = next;
          setParsed(next);
        },
        onError: () => {
          offTopicStreakRef.current = 0;
          setOffTopicNotice(null);
          setParsed(null);
          parsedRef.current = null;
          setParseError('没能理解这段需求，换种说法试试。');
        },
        getOffTopicStreak: () => offTopicStreakRef.current,
        getHistory: () => parsedRef.current,
        onConfirmRequested: async (next) => {
          const destination = next.destination;
          const dateRange = next.date_range;
          if (!destination || !dateRange) return null;
          const payload: CreateTripRequest = {
            destination,
            date_range: dateRange,
            preferences: next.preferences,
          };
          setSubmitting(true);
          try {
            const trip = await api.trips.create(payload);
            setCreatedTrip({
              id: trip.id,
              summary: `${destination.city} · ${dateRange.start_date} 至 ${dateRange.end_date}`,
            });
            return { id: trip.id };
          } catch (err) {
            setParseError(err instanceof ApiError ? err.message : '生成失败，请重试');
            return null;
          } finally {
            setSubmitting(false);
          }
        },
      }),
    [],
  );

  const runtime = useLocalRuntime(adapter);

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-4">
        <div className="h-[70vh] min-h-[420px]">
          <Thread components={{ Welcome: ConversationWelcome }} />
        </div>

        {parseError && (
          <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
            <p>{parseError}</p>
            <p className="mt-1">你可以修改上方的描述重新发送。</p>
          </div>
        )}

        {offTopicNotice && (
          <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
            <p>{offTopicNotice}</p>
            <p className="mt-1">你可以换种方式描述你的旅行想法。</p>
          </div>
        )}

        {createdTrip && (
          <div className="flex flex-col gap-2 rounded-lg border p-4">
            <h3 className="font-medium">行程已生成</h3>
            <p className="text-sm text-muted-foreground">{createdTrip.summary}</p>
            <button
              type="button"
              onClick={() => router.push(`/trips/${createdTrip.id}`)}
              className="w-full rounded-md bg-primary py-2 text-sm font-medium text-primary-foreground"
            >
              查看完整行程
            </button>
          </div>
        )}
      </div>
    </AssistantRuntimeProvider>
  );
}
