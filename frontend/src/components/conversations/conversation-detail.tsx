'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import type { ConversationDetail as ConversationDetailData } from '@/types';
import { Button } from '@/components/ui/button';
import { GenerationFailureBubble } from '@/components/trips/generation-failure-bubble';

// 只读回放(D3):自绘轻量消息列表,不复用 assistant-ui 的 Thread(其输入框无关闭开关,
// 且 vendored 源码会被命令行工具覆盖)。此处只渲染历史,不提供任何输入能力,也不触发 LLM。
export function ConversationDetail({ id }: { id: string }) {
  const [data, setData] = useState<ConversationDetailData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    api.conversations
      .get(id)
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch(() => {
        if (!cancelled) setError('加载会话失败');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
      </div>
    );
  }

  if (!data) {
    return (
      <div className="flex flex-col items-center justify-center py-24">
        <p className="text-muted-foreground">{error || '会话不存在'}</p>
        <Link href="/" className="mt-4">
          <Button variant="outline">返回新对话</Button>
        </Link>
      </div>
    );
  }

  const firstUser = data.messages.find((m) => m.role === 'user');
  const title = firstUser
    ? firstUser.content.length > 30
      ? `${firstUser.content.slice(0, 30)}…`
      : firstUser.content
    : '对话回放';

  return (
    <div>
      <Link
        href="/"
        className="mb-4 inline-block text-sm text-muted-foreground hover:text-primary"
      >
        ← 新对话
      </Link>

      <h1 className="mb-6 text-xl font-semibold">{title}</h1>

      {data.messages.length === 0 ? (
        <p className="text-sm text-muted-foreground">暂无消息</p>
      ) : (
        <div className="space-y-4">
          {data.messages.map((m) => {
            // 失败消息采用专用气泡呈现（D4），其余用通用气泡。
            if (m.type === 'GENERATION_FAILED') {
              return <GenerationFailureBubble key={m.id} message={m} />;
            }
            return (
              <div key={m.id} className={m.role === 'user' ? 'text-right' : 'text-left'}>
                <div
                  className={
                    m.role === 'user'
                      ? 'inline-block max-w-[80%] rounded-2xl bg-primary px-4 py-2 text-primary-foreground'
                      : 'inline-block max-w-[80%] rounded-2xl bg-muted px-4 py-2'
                  }
                >
                  {m.content}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {data.trip_id && (
        <div className="mt-6">
          <Link href={`/trips/${data.trip_id}`}>
            <Button>查看行程</Button>
          </Link>
        </div>
      )}
    </div>
  );
}
