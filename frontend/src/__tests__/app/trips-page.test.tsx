// frontend/src/__tests__/app/trips-page.test.tsx
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import TripsPage from '@/app/trips/page';

// app-sidebar-ui 1.4：4 条筛选场景（页面级）——带参直接访问、刷新保持、
// 无参/非法回退全部、切换同步地址栏。这些行为与 useSearchParams 读取、
// router.replace 写入同处 trips/page.tsx，故在此覆盖而非在 tabs 组件测试中。
const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  routerReplace: vi.fn(),
}));

let navSearch = '';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: mocks.routerReplace }),
  useSearchParams: () => new URLSearchParams(navSearch),
}));

vi.mock('next/link', () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

vi.mock('@/lib/api', () => ({
  api: { trips: { list: (...args: unknown[]) => mocks.list(...args) } },
}));

describe('TripsPage filter sync', () => {
  beforeEach(() => {
    navSearch = '';
    mocks.routerReplace.mockReset();
    mocks.list.mockReset();
    mocks.list.mockResolvedValue([]);
  });

  it('带参直接访问 ?filter=PLANNING 高亮「规划中」', async () => {
    navSearch = 'filter=PLANNING';
    render(<TripsPage />);
    expect(await screen.findByText('规划中')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('全部')).toHaveAttribute('aria-pressed', 'false');
  });

  it('刷新后保持：?filter=GENERATED 高亮「已生成」', async () => {
    navSearch = 'filter=GENERATED';
    render(<TripsPage />);
    expect(await screen.findByText('已生成')).toHaveAttribute('aria-pressed', 'true');
  });

  it('无参数时回退全部', async () => {
    navSearch = '';
    render(<TripsPage />);
    expect(await screen.findByText('全部')).toHaveAttribute('aria-pressed', 'true');
  });

  it('非法 filter 值回退全部', async () => {
    navSearch = 'filter=FOO';
    render(<TripsPage />);
    expect(await screen.findByText('全部')).toHaveAttribute('aria-pressed', 'true');
  });

  it('切换标签同步地址栏：点「已生成」→ replace ?filter=GENERATED', async () => {
    navSearch = '';
    render(<TripsPage />);
    await screen.findByText('全部');
    screen.getByText('已生成').click();
    expect(mocks.routerReplace).toHaveBeenCalledWith('/trips?filter=GENERATED');
  });

  it('切回「全部」时移除 filter 参数', async () => {
    navSearch = 'filter=GENERATED';
    render(<TripsPage />);
    await screen.findByText('已生成');
    screen.getByText('全部').click();
    expect(mocks.routerReplace).toHaveBeenCalledWith('/trips');
  });
});
