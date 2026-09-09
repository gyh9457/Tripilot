// frontend/src/__tests__/components/app-sidebar.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AppSidebar } from '@/components/layout/app-sidebar';

// app-sidebar-ui 5.2：覆盖主导航侧边栏本身的渲染与交互。
let navPathname = '/trips';
let navSearch = '';
let authUser: { id: string; display_name?: string; email?: string } | null = null;

vi.mock('next/navigation', () => ({
  usePathname: () => navPathname,
  useSearchParams: () => new URLSearchParams(navSearch),
}));

vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

const { logoutMock } = vi.hoisted(() => ({ logoutMock: vi.fn() }));
vi.mock('@/lib/auth-context', () => ({
  useAuth: () => ({ user: authUser, isLoading: false, logout: logoutMock }),
}));

describe('AppSidebar', () => {
  beforeEach(() => {
    navPathname = '/trips';
    navSearch = '';
    authUser = { id: 'u-1', display_name: '郭彦昊', email: 'u@x.com' };
  });

  it('品牌区呈现产品名', () => {
    render(<AppSidebar />);
    expect(screen.getByText('Tripilot')).toBeInTheDocument();
  });

  it('顶部「规划中」按钮指向对话视图 / 且为主色填充', () => {
    render(<AppSidebar />);
    expect(screen.queryByText('＋ 新建行程')).not.toBeInTheDocument();
    const planning = screen.getByText('规划中').closest('a') as HTMLElement;
    expect(planning).toHaveAttribute('href', '/');
    expect(planning.className).toContain('bg-primary');
  });

  it('导航区仅含「我的行程」，规划中入口在顶部按钮', () => {
    render(<AppSidebar />);
    expect(screen.getByText('我的行程').closest('a')).toHaveAttribute('href', '/trips');
    expect(screen.getByText('规划中').closest('a')).toHaveAttribute('href', '/');
  });

  it('遗留 ?filter=PLANNING 回退全部且不点亮规划中', () => {
    navPathname = '/trips';
    navSearch = 'filter=PLANNING';
    render(<AppSidebar />);
    expect(screen.getByText('我的行程').closest('a')).toHaveAttribute('aria-current', 'page');
    expect(screen.getByText('规划中').closest('a')).not.toHaveAttribute('aria-current');
  });

  it('在对话视图 / 时高亮规划中', () => {
    navPathname = '/';
    navSearch = '';
    render(<AppSidebar />);
    expect(screen.getByText('规划中').closest('a')).toHaveAttribute('aria-current', 'page');
    expect(screen.getByText('我的行程').closest('a')).not.toHaveAttribute('aria-current');
  });

  it('在对话详情页高亮规划中', () => {
    navPathname = '/conversations/x';
    navSearch = '';
    render(<AppSidebar />);
    expect(screen.getByText('规划中').closest('a')).toHaveAttribute('aria-current', 'page');
  });

  it('只读详情页不高亮规划中', () => {
    navPathname = '/conversations/x';
    navSearch = 'readonly=1';
    render(<AppSidebar />);
    expect(screen.getByText('规划中').closest('a')).not.toHaveAttribute('aria-current');
  });

  it('用户名缺失时回退邮箱', () => {
    authUser = { id: 'u-1', email: 'fallback@x.com' };
    render(<AppSidebar />);
    expect(screen.getByText('fallback@x.com')).toBeInTheDocument();
  });

  it('点击设置图标弹出含系统设置与退出登录的菜单', async () => {
    const user = userEvent.setup();
    render(<AppSidebar />);
    const settings = screen.getByRole('button', { name: '设置' });
    // 设置图标不得是 disabled（禁用会变灰不可点，与「呈现设置图标」冲突）
    expect(settings).not.toBeDisabled();
    await user.click(settings);
    // Base UI 菜单经 portal 异步挂载，需等待而非同步查询
    expect(await screen.findByText('系统设置')).toBeInTheDocument();
    expect(screen.getByText('退出登录')).toBeInTheDocument();
  });

  it('不呈现会话列表项', () => {
    render(<AppSidebar />);
    expect(screen.queryByText('＋ 新会话')).not.toBeInTheDocument();
    expect(screen.queryByText('还没有会话')).not.toBeInTheDocument();
  });
});
