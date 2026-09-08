// frontend/src/__tests__/components/settings-menu.test.tsx
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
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

describe('SettingsMenu', () => {
  it('渲染设置触发按钮', () => {
    render(<SettingsMenu />);
    expect(screen.getByRole('button', { name: '设置' })).toBeInTheDocument();
  });

  it('点击设置图标弹出含系统设置与退出登录的菜单', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await user.click(screen.getByRole('button', { name: '设置' }));
    expect(screen.getByText('系统设置')).toBeInTheDocument();
    expect(screen.getByText('退出登录')).toBeInTheDocument();
  });

  it('点击系统设置打开系统设置弹窗', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await user.click(screen.getByRole('button', { name: '设置' }));
    await user.click(screen.getByText('系统设置'));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('设置项待定（后续补充）')).toBeInTheDocument();
  });

  it('点击退出登录调用 logout 且无需二次确认', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await user.click(screen.getByRole('button', { name: '设置' }));
    await user.click(screen.getByText('退出登录'));
    expect(logoutMock).toHaveBeenCalledTimes(1);
  });

  it('弹窗确定按钮关闭弹窗', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await user.click(screen.getByRole('button', { name: '设置' }));
    await user.click(screen.getByText('系统设置'));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '确定' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});
