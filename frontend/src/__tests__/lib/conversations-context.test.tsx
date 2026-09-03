// frontend/src/__tests__/lib/conversations-context.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { ConversationsProvider, useConversations } from '@/lib/conversations-context';

const mockList = vi.fn();
let mockUser: { id: string } | null = { id: 'u-1' };

vi.mock('@/lib/api', () => ({
  api: { conversations: { list: (...args: unknown[]) => mockList(...args) } },
}));

vi.mock('@/lib/auth-context', () => ({
  useAuth: () => ({ user: mockUser, isLoading: false, login: vi.fn(), register: vi.fn(), logout: vi.fn() }),
}));

function Consumer() {
  const { conversations, isLoading, refresh } = useConversations();
  return (
    <div>
      <span data-testid="count">{conversations.length}</span>
      <span data-testid="loading">{String(isLoading)}</span>
      <button type="button" onClick={() => void refresh()}>
        refresh
      </button>
    </div>
  );
}

describe('ConversationsProvider', () => {
  beforeEach(() => {
    mockList.mockReset();
    mockList.mockResolvedValue([{ id: 'c1', user_id: 'u-1', title: '东京之行', created_at: '', updated_at: '' }]);
    mockUser = { id: 'u-1' };
  });

  it('fetches conversations when logged in and exposes them to children', async () => {
    render(
      <ConversationsProvider>
        <Consumer />
      </ConversationsProvider>,
    );
    expect(mockList).toHaveBeenCalledTimes(1);
    // 初次渲染后，异步取数完成
    await screen.findByTestId('count');
    expect(screen.getByTestId('count').textContent).toBe('1');
  });

  it('refresh triggers a second fetch', async () => {
    render(
      <ConversationsProvider>
        <Consumer />
      </ConversationsProvider>,
    );
    await screen.findByTestId('count');
    await act(async () => {
      screen.getByText('refresh').click();
    });
    expect(mockList).toHaveBeenCalledTimes(2);
  });

  it('does not fetch when not logged in', async () => {
    mockUser = null;
    render(
      <ConversationsProvider>
        <Consumer />
      </ConversationsProvider>,
    );
    await act(async () => {});
    expect(mockList).not.toHaveBeenCalled();
    expect(screen.getByTestId('count').textContent).toBe('0');
  });
});

