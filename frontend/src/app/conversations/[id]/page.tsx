'use client';

import { Suspense } from 'react';
import { useParams, useSearchParams } from 'next/navigation';
import { AuthGuard } from '@/components/layout/auth-guard';
import { ConversationInput } from '@/components/trips/conversation-input';
import { Skeleton } from '@/components/ui/skeleton';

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
          <div className="py-24">
            <div className="space-y-4">
              <Skeleton className="h-16 w-3/4" />
              <Skeleton className="ml-auto h-16 w-2/3" />
              <Skeleton className="h-16 w-11/12" />
            </div>
          </div>
        }
      >
        <ConversationView />
      </Suspense>
    </AuthGuard>
  );
}
