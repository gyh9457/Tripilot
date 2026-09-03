import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';

// 轻量验证页面组合,不渲染重型对话组件/守卫逻辑本身(各自已有单测)
vi.mock('@/components/trips/conversation-input', () => ({
  ConversationInput: () => <div data-testid="conversation-input" />,
}));
vi.mock('@/components/layout/auth-guard', () => ({
  AuthGuard: ({ children }: { children: React.ReactNode }) => <div data-testid="auth-guard">{children}</div>,
}));
vi.mock('next/navigation', () => ({
  redirect: vi.fn((to: string) => {
    throw new Error(`redirect:${to}`);
  }),
}));

import Home from '@/app/page';
import NewTripPage from '@/app/trips/new/page';

describe('根路径 = 新对话输入区 (design D4)', () => {
  it('在登录守卫内渲染对话输入组件', () => {
    render(<Home />);
    expect(screen.getByTestId('auth-guard')).toBeInTheDocument();
    expect(screen.getByTestId('conversation-input')).toBeInTheDocument();
  });
});

describe('/trips/new 重定向到根路径 (design D2)', () => {
  it('重定向到 /', () => {
    // next/navigation 的 redirect 通过抛出来触发导航,此处断言其以 / 为目标
    expect(() => render(<NewTripPage />)).toThrow(/redirect:\//);
  });
});
