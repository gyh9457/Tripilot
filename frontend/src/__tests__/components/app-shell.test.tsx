// frontend/src/__tests__/components/app-shell.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { AppShell } from '@/components/layout/app-shell';

// app-sidebar-ui 5.1：旧断言全部围绕已删除的会话列表（「+ 新会话」「还没有会话」、
// 会话标题链接、骨架屏），重写为覆盖外壳行为：未登录不呈现侧边栏 / 已登录呈现
// 主导航侧边栏 / 全站只呈现一个侧边栏。
let authState: { user: { id: string; display_name?: string; email?: string } | null; isLoading: boolean };
let currentPath = '/trips';

vi.mock('next/navigation', () => ({
  usePathname: () => currentPath,
  useSearchParams: () => new URLSearchParams(''),
}));

vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock('@/lib/auth-context', () => ({
  useAuth: () => authState,
}));

describe('AppShell', () => {
  beforeEach(() => {
    authState = { user: null, isLoading: false };
    currentPath = '/trips';
  });

  it('renders only content when not logged in (no sidebar)', () => {
    authState = { user: null, isLoading: false };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    expect(screen.getByText('main content')).toBeInTheDocument();
    // 未登录：侧边栏（品牌区）不渲染
    expect(screen.queryByText('Tripilot')).not.toBeInTheDocument();
  });

  it('renders the primary nav sidebar when logged in', () => {
    authState = { user: { id: 'u-1', display_name: '郭彦昊', email: 'u@x.com' }, isLoading: false };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    expect(screen.getByText('main content')).toBeInTheDocument();
    // 已登录：品牌 + 主导航两项均呈现
    expect(screen.getByText('Tripilot')).toBeInTheDocument();
    expect(screen.getByText('我的行程')).toBeInTheDocument();
    expect(screen.getByText('规划中')).toBeInTheDocument();
  });

  it('renders exactly one sidebar (no nested conversation sidebar)', () => {
    authState = { user: { id: 'u-1', display_name: 'User', email: 'u@x.com' }, isLoading: false };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    // 主导航侧边栏只出现一次：品牌区唯一
    expect(screen.getAllByText('Tripilot')).toHaveLength(1);
    // 会话列表已被移除，旧「+ 新会话」入口不应出现
    expect(screen.queryByText('＋ 新会话')).not.toBeInTheDocument();
  });

  // 认证页不呈现侧边栏：已登录用户访问 /login、/register 时也不得挂上
  it.each<string>(['/login', '/register'])(
    'renders no sidebar on %s even when logged in',
    (path) => {
      authState = { user: { id: 'u-1', display_name: '郭彦昊', email: 'u@x.com' }, isLoading: false };
      currentPath = path;
      render(
        <AppShell>
          <div>auth form</div>
        </AppShell>,
      );
      expect(screen.getByText('auth form')).toBeInTheDocument();
      expect(screen.queryByText('Tripilot')).not.toBeInTheDocument();
      expect(screen.queryByText('我的行程')).not.toBeInTheDocument();
    },
  );
});
