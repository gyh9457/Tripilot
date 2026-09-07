// frontend/src/app/trips/layout.tsx
import { AuthGuard } from '@/components/layout/auth-guard';
import { AppShell } from '@/components/layout/app-shell';

// ui-trips-list D2：进入统一外壳框架，sidebar={null} 占位（应用主导航侧边栏属独立 change）；
// 主内容区画板底 #F7F9FC 对齐设计稿帧 3:90。
export default function TripsLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthGuard>
      <AppShell sidebar={null}>
        {/* ui-trips-list D6：内容区 1136 = 两列 552 + 列间距 32（画布内容区 1200、内边距 32） */}
        <main className="mx-auto max-w-[1200px] bg-[#F7F9FC] px-8 py-6">{children}</main>
      </AppShell>
    </AuthGuard>
  );
}
