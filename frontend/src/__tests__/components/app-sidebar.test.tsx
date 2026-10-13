// frontend/src/__tests__/components/app-sidebar.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AppSidebar } from '@/components/layout/app-sidebar';
import { notifyConversationsChanged } from '@/lib/conversations-store';
import { act } from '@testing-library/react';

// app-sidebar-ui 5.2：覆盖会话列表侧边栏本身的渲染与交互。
const listMock = vi.hoisted(() => ({ list: vi.fn() }));
const createMock = vi.hoisted(() => ({ create: vi.fn(), get: vi.fn() }));
const nav = vi.hoisted(() => ({ pathname: '/', push: vi.fn() }));

vi.mock('next/navigation', () => ({
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(''),
  useRouter: () => ({ push: nav.push }),
}));

vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock('@/lib/api', () => ({
  api: {
    usage: { me: vi.fn().mockResolvedValue({ used: 0, limit: 1000, remaining: 1000, reset_at: '2026-10-14T00:00:00+00:00' }) },
    conversations: {
      list: listMock.list,
      create: createMock.create,
      get: createMock.get,
    },
  },
}));

const { logoutMock } = vi.hoisted(() => ({ logoutMock: vi.fn() }));
vi.mock('@/lib/auth-context', () => ({
  useAuth: () => ({ user: authUser, isLoading: false, logout: logoutMock }),
}));

let authUser: { id: string; display_name?: string; email?: string } | null = null;

describe('AppSidebar', () => {
  beforeEach(() => {
    nav.pathname = '/';
    nav.push.mockReset();
    listMock.list.mockReset();
    createMock.create.mockReset();
    createMock.get.mockReset();
    authUser = { id: 'u-1', display_name: '郭彦昊', email: 'u@x.com' };
    listMock.list.mockResolvedValue([]);
  });

  it('品牌区呈现产品名', () => {
    render(<AppSidebar />);
    expect(screen.getByText('Tripilot')).toBeInTheDocument();
  });

  it('呈现「＋ 新建会话」按钮且为主色填充', () => {
    render(<AppSidebar />);
    const btn = screen.getByText('＋ 新建会话');
    expect(btn.className).toContain('bg-primary');
  });

  it('不呈现「规划中」与「我的行程」', () => {
    render(<AppSidebar />);
    expect(screen.queryByText('规划中')).not.toBeInTheDocument();
    expect(screen.queryByText('我的行程')).not.toBeInTheDocument();
  });

  it('无会话时呈现空态文案', async () => {
    render(<AppSidebar />);
    expect(await screen.findByText('还没有会话，点击「新建会话」开始规划')).toBeInTheDocument();
  });

  it('空白草稿中禁用新建入口且不创建会话', async () => {
    const user = userEvent.setup();
    render(<AppSidebar />);
    const button = screen.getByRole('button', { name: '＋ 新建会话' });
    expect(button).toBeDisabled();
    await user.click(button);
    expect(createMock.create).not.toHaveBeenCalled();
  });

  it('隐藏历史空会话，并让有消息会话可以新建草稿', async () => {
    nav.pathname = '/conversations/filled';
    listMock.list.mockResolvedValueOnce([
      { id: 'empty', title: '东京之旅', has_user_message: false, updated_at: '2026-01-02' },
      { id: 'filled', title: '新对话', has_user_message: true, updated_at: '2026-01-01' },
    ]);
    const user = userEvent.setup();
    render(<AppSidebar />);
    expect(await screen.findByText('新对话')).toBeInTheDocument();
    expect(screen.queryByText('东京之旅')).not.toBeInTheDocument();
    const button = screen.getByRole('button', { name: '＋ 新建会话' });
    await waitFor(() => expect(button).toBeEnabled());
    await user.click(button);
    expect(nav.push).toHaveBeenCalledWith('/');
    expect(createMock.create).not.toHaveBeenCalled();
  });

  it('重命名过的空会话仍禁用新建入口', async () => {
    nav.pathname = '/conversations/empty';
    listMock.list.mockResolvedValueOnce([
      { id: 'empty', title: '东京之旅', has_user_message: false, updated_at: '2026-01-02' },
    ]);
    render(<AppSidebar />);
    await waitFor(() => expect(listMock.list).toHaveBeenCalled());
    expect(screen.getByRole('button', { name: '＋ 新建会话' })).toBeDisabled();
  });

  it('摘要缺失时读取历史会话详情来判断按钮状态', async () => {
    nav.pathname = '/conversations/historical';
    createMock.get.mockResolvedValueOnce({ id: 'historical', messages: [
      { id: 'm-1', role: 'user', content: '去东京' },
    ] });
    render(<AppSidebar />);
    const button = screen.getByRole('button', { name: '＋ 新建会话' });
    expect(button).toBeDisabled();
    await waitFor(() => expect(button).toBeEnabled());
    await userEvent.setup().click(button);
    expect(nav.push).toHaveBeenCalledTimes(1);
    expect(createMock.create).not.toHaveBeenCalled();
  });

  it('当前会话有消息时连续点击只导航一次', async () => {
    nav.pathname = '/conversations/filled';
    listMock.list.mockResolvedValueOnce([
      { id: 'filled', title: '新对话', has_user_message: true, updated_at: '2026-01-01' },
    ]);
    render(<AppSidebar />);
    const button = screen.getByRole('button', { name: '＋ 新建会话' });
    await waitFor(() => expect(button).toBeEnabled());
    const user = userEvent.setup();
    await user.dblClick(button);
    expect(nav.push).toHaveBeenCalledTimes(1);
  });

  it('导航完成后再次返回原会话时允许重新新建', async () => {
    nav.pathname = '/conversations/filled';
    listMock.list.mockResolvedValue([
      { id: 'filled', title: '东京之旅', has_user_message: true, updated_at: '2026-01-01' },
    ]);
    const { rerender } = render(<AppSidebar />);
    const button = screen.getByRole('button', { name: '＋ 新建会话' });
    await waitFor(() => expect(button).toBeEnabled());
    await userEvent.setup().click(button);
    expect(button).toBeDisabled();
    nav.pathname = '/';
    rerender(<AppSidebar />);
    nav.pathname = '/conversations/filled';
    rerender(<AppSidebar />);
    await waitFor(() => expect(button).toBeEnabled());
  });

  it('忽略刷新后才返回的过期列表', async () => {
    let resolveOld!: (items: unknown[]) => void;
    listMock.list.mockImplementationOnce(() => new Promise((resolve) => { resolveOld = resolve; }));
    listMock.list.mockResolvedValueOnce([
      { id: 'filled', title: '东京之旅', has_user_message: true, updated_at: '2026-01-02' },
    ]);
    render(<AppSidebar />);
    act(() => notifyConversationsChanged());
    expect(await screen.findByText('东京之旅')).toBeInTheDocument();
    await act(async () => resolveOld([
      { id: 'stale', title: '旧列表', has_user_message: true, updated_at: '2026-01-01' },
    ]));
    expect(screen.getByText('东京之旅')).toBeInTheDocument();
    expect(screen.queryByText('旧列表')).not.toBeInTheDocument();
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
    expect(settings).not.toBeDisabled();
    await user.click(settings);
    expect(await screen.findByText('系统设置')).toBeInTheDocument();
    expect(screen.getByText('退出登录')).toBeInTheDocument();
  });
});
