'use client';

import { Suspense } from 'react';
import { useParams, useSearchParams } from 'next/navigation';
import { AuthGuard } from '@/components/layout/auth-guard';
import { ConversationInput } from '@/components/trips/conversation-input';

/**
 * 薄包装（D2 合一）：与 `/` 共用同一对话组件，由路由参数锁定会话。
 * `?readonly=1` 时为只读回放（D6），由卡片按行程状态分发跳转。
 */
function ConversationView() {
  const { id } = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const readOnly = searchParams.get('readonly') === '1';

  return <ConversationInput conversationId={id} readOnly={readOnly} />;
}

export default function ConversationPage() {
  return (
    <AuthGuard>
      {/* useSearchParams 需 Suspense 边界，否则静态预渲染阶段会报错 */}
      <Suspense
        fallback={
          <div className="flex items-center justify-center py-24">
            <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
          </div>
        }
      >
        <ConversationView />
      </Suspense>
    </AuthGuard>
  );
}
