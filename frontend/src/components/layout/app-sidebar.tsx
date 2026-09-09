// frontend/src/components/layout/app-sidebar.tsx
'use client';

import Link from 'next/link';
import { usePathname, useSearchParams } from 'next/navigation';
import { useAuth } from '@/lib/auth-context';
import { SettingsMenu } from '@/components/layout/settings-menu';

// app-sidebar-ui 2.x：应用主导航侧边栏，对齐 Ardot 画布 13 份一致复制的结构。
// 度量：容器 240 宽 / 满高 / 白底，水平内边距 16（内容宽 208）。

// app-sidebar-ui 2.5：选中态按当前视图判定，不照抄画布（画布 13 份复制固定高亮第一项，
// 属复制时未逐页调整，页 1 是「我的行程」页却高亮「规划中」）。
function useActiveNav(): 'planning' | 'trips' | null {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  if (pathname === '/') return 'planning';
  if (pathname.startsWith('/conversations/') && searchParams.get('readonly') !== '1') return 'planning';
  if (pathname === '/trips') return 'trips';
  return null;
}

export function AppSidebar() {
  const { user } = useAuth();
  const active = useActiveNav();

  // app-sidebar-ui 2.6：display_name 缺失时回退邮箱
  const displayName = user?.display_name || user?.email || '';
  const initial = displayName.charAt(0);

  const navItems = [
    { key: 'trips', label: '我的行程', href: '/trips' },
  ] as const;

  return (
    <aside className="sticky top-0 flex h-screen w-[240px] shrink-0 flex-col bg-white px-4 py-6">
      {/* 2.2 品牌区：Logo 标记 28×28 r8 主色 + 产品名 Inter Bold 18，间距 12，距顶 24 */}
      <div className="flex items-center gap-3">
        <div className="h-7 w-7 rounded-lg bg-primary" />
        <span className="font-sans text-[18px] font-bold text-primary">
          Tripilot
        </span>
      </div>

      {/* 2.3 规划中：复用原「＋ 新建行程」主色填充按钮样式，作为唯一规划入口（D1）；
          占原 CTA 槽位、指向对话视图 /；不在 navItems 内，避免与「我的行程」重复 */}
      <Link
        href="/"
        aria-current={active === 'planning' ? 'page' : undefined}
        className="mt-5 flex h-10 w-[208px] items-center justify-center rounded-btn bg-primary font-sans text-[14px] font-medium text-white"
      >
        规划中
      </Link>

      {/* 2.4 导航区：每项 208×38 r8、间距 14（画布 y=140 / y=192），距按钮 28 */}
      <nav className="mt-7 flex flex-col gap-[14px]">
        {navItems.map((item) => {
          const isActive = active === item.key;
          return (
            <Link
              key={item.key}
              href={item.href}
              aria-current={isActive ? 'page' : undefined}
              className={`flex h-[38px] w-[208px] items-center rounded-sm px-3 font-sans text-[14px] font-normal ${
                isActive ? 'bg-primary-soft text-primary' : 'text-muted-foreground'
              }`}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>

      {/* 2.6/2.7 底部用户区：头像 36×36 r18 + 首字 Bold 14 主色，用户名 Regular 14 文本主色，
          设置图标 28×28 右对齐，点击弹出下拉菜单（系统设置 / 退出登录） */}
      <div className="mt-auto flex items-center gap-3">
        <div
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary-soft font-sans text-[14px] font-bold text-primary"
        >
          {initial}
        </div>
        <span className="truncate font-sans text-[14px] font-normal text-foreground">
          {displayName}
        </span>
        <SettingsMenu />
      </div>
    </aside>
  );
}
