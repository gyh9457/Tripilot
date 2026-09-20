// frontend/src/__tests__/components/app-shell.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { AppShell } from '@/components/layout/app-shell';

// app-sidebar-ui 5.1：覆盖外壳行为——未登录不呈现侧边栏 / 已登录呈现会话列表侧边栏 /
// 全站只呈现一个侧边栏 / 认证页不呈现侧边栏。
let authState: {
  user: { id: string; display_name?: string; email?: string } | null;
  isLoading: boolean;
};
let currentPath = '/';

const listMock = vi.hoisted(() => ({ list: vi.fn() }));

vi.mock('next/navigation', () => ({
  usePathname: () => currentPath,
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
  api: { conversations: { list: listMock.list } },
}));

vi.mock('@/lib/auth-context', () => ({
  useAuth: () => authState,
}));

describe('AppShell', () => {
  beforeEach(() => {
    authState = { user: null, isLoading: false };
    currentPath = '/';
    listMock.list.mockResolvedValue([]);
  });

  it('renders only content when not logged in (no sidebar)', () => {
    authState = { user: null, isLoading: false };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    expect(screen.getByText('main content')).toBeInTheDocument();
    expect(screen.queryByText('Tripilot')).not.toBeInTheDocument();
  });

  it('renders the conversation-list sidebar when logged in', async () => {
    authState = { user: { id: 'u-1', display_name: '郭彦昊', email: 'u@x.com' }, isLoading: false };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    expect(screen.getByText('main content')).toBeInTheDocument();
    // 已登录：品牌 + 新建会话按钮呈现
    expect(screen.getByText('Tripilot')).toBeInTheDocument();
    expect(screen.getByText('＋ 新建会话')).toBeInTheDocument();
    // 旧「我的行程」「规划中」导航已移除
    expect(screen.queryByText('我的行程')).not.toBeInTheDocument();
    expect(screen.queryByText('规划中')).not.toBeInTheDocument();
    // 空态文案（api 返回空列表）
    expect(await screen.findByText('还没有会话，点击「新建会话」开始规划')).toBeInTheDocument();
  });

  it('renders exactly one sidebar (no nested conversation sidebar)', () => {
    authState = { user: { id: 'u-1', display_name: 'User', email: 'u@x.com' }, isLoading: false };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    expect(screen.getAllByText('Tripilot')).toHaveLength(1);
    expect(screen.queryByText('＋ 新会话')).not.toBeInTheDocument();
  });

  // 认证页不呈现侧边栏：已登录用户访问 /login、/register 时也不得挂上
  it.each<string>(['/login', '/register'])(
    'renders no sidebar on %s even when logged in',
    (path) => {
      authState = {
        user: { id: 'u-1', display_name: '郭彦昊', email: 'u@x.com' },
        isLoading: false,
      };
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
