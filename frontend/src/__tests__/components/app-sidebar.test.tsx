// frontend/src/__tests__/components/app-sidebar.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AppSidebar } from '@/components/layout/app-sidebar';

// app-sidebar-ui 5.2：覆盖会话列表侧边栏本身的渲染与交互。
const listMock = vi.hoisted(() => ({ list: vi.fn() }));
const createMock = vi.hoisted(() => ({ create: vi.fn() }));

vi.mock('next/navigation', () => ({
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(''),
  useRouter: () => ({ push: vi.fn() }),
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
    conversations: {
      list: listMock.list,
      create: createMock.create,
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
    expect(
      await screen.findByText('还没有会话，点击「新建会话」开始规划'),
    ).toBeInTheDocument();
  });

  it('点击「＋ 新建会话」触发创建', async () => {
    createMock.create.mockResolvedValueOnce({ id: 'new-c' });
    const user = userEvent.setup();
    render(<AppSidebar />);
    await user.click(screen.getByText('＋ 新建会话'));
    expect(createMock.create).toHaveBeenCalledTimes(1);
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
