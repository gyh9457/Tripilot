// frontend/src/app/trips/layout.tsx
import { Suspense } from 'react';
import { AuthGuard } from '@/components/layout/auth-guard';

// app-sidebar-ui 3.2：移除此前嵌套的那层 AppShell sidebar={null}——根布局已提供外壳与主导航侧边栏，
// 内层空壳从未真正去掉侧边栏，只会重复套一层布局。侧边栏自此统一由根布局提供。
// 主内容区画板底 #F7F9FC 对齐设计稿帧 3:90。
export default function TripsLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthGuard>
      {/* app-sidebar-ui 1.3：页面通过 useSearchParams 读取筛选参数，需 Suspense 边界 */}
      <Suspense fallback={null}>
        {/* ui-trips-list D6：内容区 1136 = 两列 552 + 列间距 32（画布内容区 1200、内边距 32） */}
        <main className="mx-auto max-w-[1200px] bg-background px-8 py-8">{children}</main>
      </Suspense>
    </AuthGuard>
  );
}
