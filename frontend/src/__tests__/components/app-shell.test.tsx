// frontend/src/__tests__/components/app-shell.test.tsx
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { AppShell } from '@/components/layout/app-shell';
import { ConversationSidebar } from '@/components/layout/conversation-sidebar';

const mockList = vi.fn();

vi.mock('@/lib/api', () => ({
  api: { conversations: { list: (...args: unknown[]) => mockList(...args) } },
}));

vi.mock('@/lib/auth-context', () => ({
  useAuth: () => mockAuth,
}));

vi.mock('@/lib/conversations-context', () => ({
  useConversations: () => mockConversations,
}));

let mockAuth: { user: { id: string } | null; isLoading: boolean };
let mockConversations: {
  conversations: { id: string; title: string }[];
  isLoading: boolean;
  refresh: () => void;
};

describe('AppShell + ConversationSidebar', () => {
  it('renders only content when not logged in (no sidebar)', () => {
    mockAuth = { user: null, isLoading: false };
    mockConversations = { conversations: [], isLoading: false, refresh: () => {} };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    expect(screen.getByText('main content')).toBeInTheDocument();
    expect(screen.queryByText('新会话')).not.toBeInTheDocument();
  });

  it('renders sidebar when logged in, with nav entries and titles', () => {
    mockAuth = { user: { id: 'u-1' }, isLoading: false };
    mockConversations = {
      conversations: [
        { id: 'c1', title: '东京三日游' },
        { id: 'c2', title: '北海道滑雪' },
      ],
      isLoading: false,
      refresh: () => {},
    };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    expect(screen.getByText('+ 新会话')).toBeInTheDocument();
    expect(screen.getByText('我的行程')).toBeInTheDocument();
    expect(screen.getByText('东京三日游')).toBeInTheDocument();
    expect(screen.getByText('北海道滑雪')).toBeInTheDocument();
    // 列表项链接到对应会话详情
    expect(screen.getByText('东京三日游').closest('a')).toHaveAttribute(
      'href',
      '/conversations/c1',
    );
    // 新会话入口指向根路径（design D4：根路径即新对话输入区）
    expect(screen.getByText('+ 新会话').closest('a')).toHaveAttribute('href', '/');
    expect(screen.getByText('我的行程').closest('a')).toHaveAttribute('href', '/trips');
  });

  it('shows empty state when logged in but no conversations', () => {
    mockAuth = { user: { id: 'u-1' }, isLoading: false };
    mockConversations = { conversations: [], isLoading: false, refresh: () => {} };
    render(
      <AppShell>
        <div>main content</div>
      </AppShell>,
    );
    expect(screen.getByText('还没有会话')).toBeInTheDocument();
  });

  it('ConversationSidebar shows skeleton while loading', () => {
    mockAuth = { user: { id: 'u-1' }, isLoading: false };
    mockConversations = { conversations: [], isLoading: true, refresh: () => {} };
    render(<ConversationSidebar />);
    // 标题区出现（加载态不应有具体会话标题）
    expect(screen.queryByText('东京三日游')).not.toBeInTheDocument();
  });
});
