'use client';

import { useMemo, useState } from 'react';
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
import { ParsedSummary, getMissingTokens } from './parsed-summary';

const SCENARIO_SUGGESTIONS = [
  { text: '亲子出游', prompt: '带娃去上海玩两天，轻松一点，多去儿童友好景点' },
  { text: '蜜月旅行', prompt: '和伴侣去三亚度蜜月，浪漫安静，预算充足' },
  { text: '商务出差', prompt: '去北京出差三天，靠近国贸，高效紧凑' },
  { text: '背包穷游', prompt: '一个人背包去成都玩一周，预算经济，吃遍小吃' },
];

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

export function ConversationInput() {
  const router = useRouter();
  const [parsed, setParsed] = useState<ParsedRequirement | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const adapter = useMemo(
    () =>
      createRequirementAdapter({
        onParsed: (next) => {
          setParseError(null);
          setParsed(next);
        },
        onError: () => {
          setParsed(null);
          setParseError('没能理解这段需求，换种说法试试。');
        },
      }),
    [],
  );

  const runtime = useLocalRuntime(adapter);

  async function handleConfirm() {
    if (!parsed || getMissingTokens(parsed).length > 0) return;
    const destination = parsed.destination;
    const dateRange = parsed.date_range;
    if (!destination || !dateRange) return;

    const payload: CreateTripRequest = {
      destination,
      date_range: dateRange,
      preferences: parsed.preferences,
    };

    setSubmitting(true);
    try {
      const trip = await api.trips.create(payload);
      router.push(`/trips/${trip.id}`);
    } catch (err) {
      setParseError(err instanceof ApiError ? err.message : '生成失败，请重试');
      setSubmitting(false);
    }
  }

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

        {parsed && (
          <ParsedSummary
            parsed={parsed}
            onChange={setParsed}
            onConfirm={handleConfirm}
            submitting={submitting}
          />
        )}
      </div>
    </AssistantRuntimeProvider>
  );
}
