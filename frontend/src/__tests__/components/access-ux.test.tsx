import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { LoginForm } from '@/components/auth/login-form';
import RegisterPage from '@/app/register/page';
import { GenerationFailureBubble } from '@/components/trips/generation-failure-bubble';
import { SettingsMenu } from '@/components/layout/settings-menu';
const { usage } = vi.hoisted(() => ({ usage: vi.fn() }));
vi.mock('@/lib/api', () => ({ api: { usage: { me: usage } } }));
vi.mock('@/lib/auth-context', () => ({
  useAuth: () => ({ user: { id: 'u' }, login: vi.fn(), logout: vi.fn() }),
}));
vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }));
beforeEach(() => {
  usage.mockReset();
  usage.mockResolvedValue({
    used: 12,
    limit: 1000,
    remaining: 988,
    reset_at: '2026-10-14T00:00:00+00:00',
  });
  vi.stubEnv('NEXT_PUBLIC_REGISTRATION_ENABLED', 'false');
});
describe('access UX', () => {
  it('hides registration by default and preserves hidden forgot password', () => {
    render(<LoginForm />);
    expect(screen.queryByText('立即注册')).not.toBeInTheDocument();
    expect(screen.queryByText('忘记密码？')).not.toBeInTheDocument();
  });
  it('shows unavailable registration with login link', () => {
    render(<RegisterPage />);
    expect(screen.getByText('注册暂未开放')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '返回登录' })).toHaveAttribute('href', '/login');
  });
  it('loads own current counts when account menu opens', async () => {
    render(<SettingsMenu />);
    expect(usage).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: '设置' }));
    expect(await screen.findByTestId('model-usage')).toHaveTextContent('已用 12 / 1000');
    expect(screen.getByTestId('model-usage')).toHaveTextContent('剩余 988');
    expect(screen.getByTestId('usage-reset-time')).toHaveTextContent(
      new Date('2026-10-14T00:00:00+00:00').toLocaleString(),
    );
  });
  it('refreshes changed counts on each menu opening', async () => {
    const user = userEvent.setup();
    render(<SettingsMenu />);
    await user.click(screen.getByRole('button', { name: '设置' }));
    expect(await screen.findByTestId('model-usage')).toHaveTextContent('已用 12');
    await user.keyboard('{Escape}');
    usage.mockResolvedValue({ used: 15, limit: 1000, remaining: 985, reset_at: '2026-10-14T00:00:00+00:00' });
    await user.click(screen.getByRole('button', { name: '设置' }));
    expect(await screen.findByText(/已用 15/)).toBeInTheDocument();
  });

  it('localizes persisted quota recovery and requires manual retry', () => {
    const retry = vi.fn();
    const reset = '2026-10-14T00:00:00+00:00';
    render(
      <GenerationFailureBubble
        message={{
          id: 'f',
          content: `model_quota_exceeded: 今日模型调用额度已用尽，请于 ${reset} 后重试。`,
        }}
        onRetry={retry}
      />,
    );
    expect(screen.getByTestId('quota-recovery-time')).toHaveTextContent(
      new Date(reset).toLocaleString(),
    );
    expect(screen.queryByText(/2026-10-14T/)).not.toBeInTheDocument();
    expect(retry).not.toHaveBeenCalled();
  });
});
