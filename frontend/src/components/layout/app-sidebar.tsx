// frontend/src/components/layout/app-sidebar.tsx
'use client';

import Link from 'next/link';
import { usePathname, useSearchParams } from 'next/navigation';
import { Settings } from 'lucide-react';
import { useAuth } from '@/lib/auth-context';

// app-sidebar-ui 2.x：应用主导航侧边栏，对齐 Ardot 画布 13 份一致复制的结构。
// 度量：容器 240 宽 / 满高 / 白底，水平内边距 16（内容宽 208）。
const PRIMARY = '#2C6ECB';

// app-sidebar-ui 2.5：选中态按当前视图判定，不照抄画布（画布 13 份复制固定高亮第一项，
// 属复制时未逐页调整，页 1 是「我的行程」页却高亮「规划中」）。
function useActiveNav(): 'planning' | 'trips' | null {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  if (pathname !== '/trips') return null;
  return searchParams.get('filter') === 'PLANNING' ? 'planning' : 'trips';
}

export function AppSidebar() {
  const { user } = useAuth();
  const active = useActiveNav();

  // app-sidebar-ui 2.6：display_name 缺失时回退邮箱
  const displayName = user?.display_name || user?.email || '';
  const initial = displayName.charAt(0);

  const navItems = [
    { key: 'planning', label: '规划中', href: '/trips?filter=PLANNING' },
    { key: 'trips', label: '我的行程', href: '/trips' },
  ] as const;

  return (
    <aside className="sticky top-0 flex h-screen w-[240px] shrink-0 flex-col bg-white px-4 py-6">
      {/* 2.2 品牌区：Logo 标记 28×28 r8 主色 + 产品名 Inter Bold 18，间距 12，距顶 24 */}
      <div className="flex items-center gap-3">
        <div className="h-7 w-7 rounded-lg" style={{ backgroundColor: PRIMARY }} />
        <span className="font-['Inter'] text-[18px] font-bold" style={{ color: PRIMARY }}>
          Tripilot
        </span>
      </div>

      {/* 2.3 新建行程：208×40 r10 主色填充 + Medium 14 白字，距品牌区 20 */}
      <Link
        href="/"
        className="mt-5 flex h-10 w-[208px] items-center justify-center rounded-[10px] font-['Noto_Sans_SC'] text-[14px] font-medium text-white"
        style={{ backgroundColor: PRIMARY }}
      >
        ＋ 新建行程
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
              className={`flex h-[38px] w-[208px] items-center rounded-[8px] px-3 font-['Noto_Sans_SC'] text-[14px] font-normal ${
                isActive ? 'bg-[#E8F0FB]' : ''
              }`}
              style={{ color: isActive ? PRIMARY : '#8A8F95' }}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>

      {/* 2.6/2.7 底部用户区：头像 36×36 r18 + 首字 Bold 14 主色，用户名 Regular 14 #1B1E21，
          设置图标 28×28 右对齐，点击行为以空回调预留（不可用 disabled，会变灰不可点） */}
      <div className="mt-auto flex items-center gap-3">
        <div
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#E8F0FB] font-['Noto_Sans_SC'] text-[14px] font-bold"
          style={{ color: PRIMARY }}
        >
          {initial}
        </div>
        <span className="truncate font-['Noto_Sans_SC'] text-[14px] font-normal text-[#1B1E21]">
          {displayName}
        </span>
        <button
          type="button"
          aria-label="设置"
          onClick={() => {}}
          className="ml-auto flex h-7 w-7 shrink-0 items-center justify-center text-[#8A8F95]"
        >
          <Settings className="h-6 w-6" />
        </button>
      </div>
    </aside>
  );
}
