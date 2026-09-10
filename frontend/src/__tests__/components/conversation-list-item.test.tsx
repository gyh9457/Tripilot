// frontend/src/__tests__/components/conversation-list-item.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ConversationListItem } from '@/components/layout/conversation-list-item';

// jsdom 缺省缺少这些方法，Base UI Dialog 需要；在此补齐避免运行期报错。
if (!window.HTMLElement.prototype.hasPointerCapture) {
  window.HTMLElement.prototype.hasPointerCapture = () => false;
}
if (!window.HTMLElement.prototype.scrollIntoView) {
  window.HTMLElement.prototype.scrollIntoView = () => {};
}

const renameMock = vi.hoisted(() => ({ rename: vi.fn() }));
const deleteMock = vi.hoisted(() => ({ delete: vi.fn() }));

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
      rename: renameMock.rename,
      delete: deleteMock.delete,
    },
  },
}));

describe('ConversationListItem', () => {
  beforeEach(() => {
    renameMock.rename.mockResolvedValue({ id: 'c-1', title: '改后标题' });
    deleteMock.delete.mockResolvedValue(undefined);
  });

  it('呈现标题与日期', () => {
    render(
      <ConversationListItem
        id="c-1"
        title="我的行程"
        updatedAt="2026-09-10T10:00:00Z"
        selected={false}
        hasTrip={false}
      />,
    );
    expect(screen.getByText('我的行程')).toBeInTheDocument();
  });

  it('点开会话操作菜单含重命名与删除', async () => {
    const user = userEvent.setup();
    render(
      <ConversationListItem
        id="c-1"
        title="我的行程"
        updatedAt="2026-09-10T10:00:00Z"
        selected={false}
        hasTrip={false}
      />,
    );
    await user.click(screen.getByRole('button', { name: '会话操作' }));
    expect(await screen.findByText('重命名')).toBeInTheDocument();
    expect(screen.getByText('删除')).toBeInTheDocument();
  });

  it('重命名：就地输入并保存回调 onRenamed', async () => {
    const user = userEvent.setup();
    const onRenamed = vi.fn();
    render(
      <ConversationListItem
        id="c-1"
        title="旧标题"
        updatedAt="2026-09-10T10:00:00Z"
        selected={false}
        hasTrip={false}
        onRenamed={onRenamed}
      />,
    );
    await user.click(screen.getByRole('button', { name: '会话操作' }));
    await user.click(await screen.findByText('重命名'));
    const input = screen.getByLabelText('重命名会话') as HTMLInputElement;
    expect(input.value).toBe('旧标题');
    await user.clear(input);
    await user.type(input, '新标题{Enter}');
    expect(onRenamed).toHaveBeenCalledWith('c-1', '新标题');
    // 退出编辑态，输入框消失
    expect(screen.queryByLabelText('重命名会话')).not.toBeInTheDocument();
  });

  it('重命名取消（Esc）不触发保存', async () => {
    const user = userEvent.setup();
    const onRenamed = vi.fn();
    render(
      <ConversationListItem
        id="c-1"
        title="旧标题"
        updatedAt="2026-09-10T10:00:00Z"
        selected={false}
        hasTrip={false}
        onRenamed={onRenamed}
      />,
    );
    await user.click(screen.getByRole('button', { name: '会话操作' }));
    await user.click(await screen.findByText('重命名'));
    const input = screen.getByLabelText('重命名会话') as HTMLInputElement;
    await user.type(input, '临时{escape}');
    expect(onRenamed).not.toHaveBeenCalled();
  });

  it('删除：确认对话框触发 onDeleted', async () => {
    const user = userEvent.setup();
    const onDeleted = vi.fn();
    render(
      <ConversationListItem
        id="c-1"
        title="我的行程"
        updatedAt="2026-09-10T10:00:00Z"
        selected={false}
        hasTrip={false}
        onDeleted={onDeleted}
      />,
    );
    await user.click(screen.getByRole('button', { name: '会话操作' }));
    await user.click(await screen.findByText('删除'));
    const confirm = await screen.findByRole('button', { name: '删除' });
    await user.click(confirm);
    expect(onDeleted).toHaveBeenCalledWith('c-1');
  });
});
