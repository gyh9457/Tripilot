// frontend/src/__tests__/components/settings-dialog.test.tsx
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { SettingsDialog } from '@/components/layout/settings-dialog';

// settings-menu 5：系统设置弹窗自身的结构与关闭行为。
describe('SettingsDialog', () => {
  it('打开时显示标题、占位内容、取消与确定', () => {
    render(<SettingsDialog open onOpenChange={() => {}} />);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('系统设置')).toBeInTheDocument();
    expect(screen.getByText('设置项待定（后续补充）')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '取消' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '确定' })).toBeInTheDocument();
  });

  it('点击确定触发关闭（不持久化）', async () => {
    const user = userEvent.setup();
    const onOpenChange = vi.fn();
    render(<SettingsDialog open onOpenChange={onOpenChange} />);
    await user.click(screen.getByRole('button', { name: '确定' }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it('点击取消触发关闭', async () => {
    const user = userEvent.setup();
    const onOpenChange = vi.fn();
    render(<SettingsDialog open onOpenChange={onOpenChange} />);
    await user.click(screen.getByRole('button', { name: '取消' }));
    // 取消走 Base UI 的 DialogClose，回调为 (open, eventDetails) 两参
    expect(onOpenChange).toHaveBeenCalledWith(false, expect.anything());
  });
});
