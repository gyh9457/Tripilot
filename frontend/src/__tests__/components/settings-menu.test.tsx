// frontend/src/__tests__/components/settings-menu.test.tsx
import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { api } from '@/lib/api';
import { SettingsMenu } from '@/components/layout/settings-menu';

// settings-menu 5：覆盖设置图标下拉菜单与系统设置弹窗的交互。
const { logoutMock } = vi.hoisted(() => ({ logoutMock: vi.fn() }));

vi.mock('@/lib/auth-context', () => ({
  useAuth: () => ({
    user: { id: 'u-1', display_name: '测试', email: 't@x.com' },
    isLoading: false,
    logout: logoutMock,
  }),
}));

// Base UI（@base-ui/react）的下拉菜单与弹窗经 portal 异步挂载（floating-ui 定位），
// 点击后不能同步查询，一律先 findBy* 等到挂载完成。
async function openMenu(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: '设置' }));
  return screen.findByText('系统设置');
}

describe('SettingsMenu', () => {
  it('仅对已授权用户展示内部评测入口', async () => {
    const access = vi.spyOn(api.knowledgeEvals, 'access').mockResolvedValue({ allowed: true });
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await openMenu(user);
    expect(await screen.findByRole('menuitem', { name: '旅行知识评测' })).toHaveAttribute('href', '/internal/knowledge-evals');
    access.mockRestore();
  });

  it('未授权时隐藏内部评测入口', async () => {
    const access = vi.spyOn(api.knowledgeEvals, 'access').mockResolvedValue({ allowed: false });
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await openMenu(user);
    await waitFor(() => expect(access).toHaveBeenCalled());
    expect(screen.queryByText('旅行知识评测')).not.toBeInTheDocument();
    access.mockRestore();
  });

  it('渲染设置触发按钮', () => {
    render(<SettingsMenu />);
    expect(screen.getByRole('button', { name: '设置' })).toBeInTheDocument();
  });

  it('点击设置图标弹出含系统设置与退出登录的菜单', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await openMenu(user);
    expect(screen.getByText('系统设置')).toBeInTheDocument();
    expect(screen.getByText('退出登录')).toBeInTheDocument();
  });

  it('点击系统设置打开系统设置弹窗', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await user.click(await openMenu(user));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('设置项待定（后续补充）')).toBeInTheDocument();
  });

  it('点击退出登录调用 logout 且无需二次确认', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await openMenu(user);
    await user.click(screen.getByText('退出登录'));
    expect(logoutMock).toHaveBeenCalledTimes(1);
  });

  it('弹窗确定按钮关闭弹窗', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await user.click(await openMenu(user));
    await screen.findByRole('dialog');
    await user.click(screen.getByRole('button', { name: '确定' }));
    // 关闭同样带离场过渡，需要等待移除
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });
});
