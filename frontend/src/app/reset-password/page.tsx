'use client';

import { Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import { ResetPasswordForm, ResetPasswordInvalid } from '@/components/auth/reset-password-form';

function ResetPasswordView() {
  // useSearchParams 须包在 Suspense 边界内，否则静态预渲染阶段会报错（Next 16）。
  const searchParams = useSearchParams();
  const token = searchParams.get('token');

  if (!token) {
    return <ResetPasswordInvalid />;
  }
  return <ResetPasswordForm token={token} />;
}

export default function ResetPasswordPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/50 px-4">
      {/* useSearchParams 需 Suspense 边界，否则静态预渲染阶段会报错 */}
      <Suspense
        fallback={
          <div className="w-full max-w-md rounded-lg border bg-card p-6 text-center text-sm text-muted-foreground">
            加载中...
          </div>
        }
      >
        <ResetPasswordView />
      </Suspense>
    </div>
  );
}
