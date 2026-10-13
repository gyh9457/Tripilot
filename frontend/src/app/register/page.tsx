import Link from 'next/link';
import { RegisterForm } from '@/components/auth/register-form';

export default function RegisterPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/50 px-4">
      {process.env.NEXT_PUBLIC_REGISTRATION_ENABLED === 'true' ? (
        <RegisterForm />
      ) : (
        <div className="space-y-4 text-center">
          <h1 className="text-lg font-semibold">注册暂未开放</h1>
          <p className="text-sm text-muted-foreground">请联系管理员开通账号。</p>
          <Link href="/login" className="underline">
            返回登录
          </Link>
        </div>
      )}
    </div>
  );
}
