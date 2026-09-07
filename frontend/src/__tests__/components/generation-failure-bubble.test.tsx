// frontend/src/__tests__/components/generation-failure-bubble.test.tsx
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { GenerationFailureBubble } from '@/components/trips/generation-failure-bubble';

describe('GenerationFailureBubble', () => {
  it('渲染失败标签与失败内容（D4 错误态呈现）', () => {
    render(
      <GenerationFailureBubble message={{ id: 'm-1', content: 'LLM 返回异常' }} />,
    );
    expect(screen.getByText('生成失败')).toBeDefined();
    expect(screen.getByText('LLM 返回异常')).toBeDefined();
  });

  it('未传 onRetry 时不显示重试按钮（只读场景）', () => {
    render(<GenerationFailureBubble message={{ id: 'm-1', content: '失败' }} />);
    expect(screen.queryByText(/重试生成/)).toBeNull();
  });

  it('传 onRetry 时点击触发回调', async () => {
    const onRetry = vi.fn();
    render(
      <GenerationFailureBubble
        message={{ id: 'm-1', content: '失败' }}
        onRetry={onRetry}
      />,
    );
    await userEvent.click(screen.getByText('重试生成'));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('retrying 状态下按钮禁用且文案切换', () => {
    const onRetry = vi.fn();
    render(
      <GenerationFailureBubble
        message={{ id: 'm-1', content: '失败' }}
        retrying
        onRetry={onRetry}
      />,
    );
    const btn = screen.getByText('正在重新生成…') as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
  });
});
