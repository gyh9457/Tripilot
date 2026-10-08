import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';

// 把 next/link 降级为普通 <a>，避免 jsdom 触发真实导航
vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    // eslint-disable-next-line jsx-a11y/anchor-has-content
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

import { GenerationStatusChip } from '@/components/trips/generation-status-chip';
import { ConversationHeader } from '@/components/trips/conversation-header';
import { PlanDaySection } from '@/components/trips/plan-day-section';
import { GenerationProgressCard } from '@/components/trips/generation-progress-card';
import type { Day } from '@/types';

const day: Day = {
  id: 'd-1',
  day_number: 1,
  date: '2026-09-05',
  items: [
    {
      id: 'i-1',
      name: '迪士尼乐园',
      start_time: '09:00',
      type: 'attraction',
      description: '',
      location: null,
      end_time: null,
      order: 1,
    },
    {
      id: 'i-2',
      name: '新开的美术馆',
      start_time: '14:00',
      type: 'attraction',
      description: '',
      location: null,
      end_time: null,
      order: 2,
    },
  ],
} as unknown as Day;

describe('GenerationStatusChip（五态状态标识 D8）', () => {
  it('三态均以 data-state 呈现', () => {
    const { rerender } = render(<GenerationStatusChip state="generating" />);
    expect(screen.getByTestId('generation-status-chip')).toHaveAttribute(
      'data-state',
      'generating',
    );
    rerender(<GenerationStatusChip state="generated" />);
    expect(screen.getByTestId('generation-status-chip')).toHaveAttribute('data-state', 'generated');
    rerender(<GenerationStatusChip state="failed" />);
    expect(screen.getByTestId('generation-status-chip')).toHaveAttribute('data-state', 'failed');
    expect(screen.getByText('生成失败')).toBeInTheDocument();
  });
});

describe('ConversationHeader（会话头部 D7）', () => {
  it('已生成且带 conversationId 时显示「查看行程 →」', () => {
    render(<ConversationHeader title="上海 3 日游" state="generated" conversationId="c-1" />);
    const link = screen.getByText('查看行程 →').closest('a');
    expect(link).toHaveAttribute('href', '/conversations/c-1?readonly=1');
  });
  it('生成中 / 失败时隐藏「查看行程」', () => {
    const { rerender } = render(
      <ConversationHeader title="上海 3 日游" state="generating" conversationId="c-1" />,
    );
    expect(screen.queryByText('查看行程 →')).toBeNull();
    rerender(<ConversationHeader title="上海 3 日游" state="failed" conversationId="c-1" />);
    expect(screen.queryByText('查看行程 →')).toBeNull();
  });
  it('缺 conversationId 时不提供跳转入口', () => {
    render(<ConversationHeader title="上海 3 日游" state="generated" conversationId={null} />);
    expect(screen.queryByText('查看行程 →')).toBeNull();
  });
});

describe('PlanDaySection（每日段落 D5/D6）', () => {
  it('高亮新增条目并标注「（新增）」', () => {
    render(<PlanDaySection day={day} highlightIds={new Set(['i-2'])} />);
    expect(screen.getByText('新开的美术馆')).toBeInTheDocument();
    expect(screen.getByText('（新增）')).toBeInTheDocument();
    expect(screen.queryByText('迪士尼乐园（新增）')).toBeNull();
  });
  it('无高亮集合时不标注', () => {
    render(<PlanDaySection day={day} />);
    expect(screen.queryByText('（新增）')).toBeNull();
  });
  it('有白名单内 cover_image 时渲染外链图（https 归一 + no-referrer）', () => {
    render(
      <PlanDaySection day={{ ...day, cover_image: 'http://store.is.autonavi.com/showpic/abc' }} />,
    );
    const img = screen.getByTestId('plan-day-cover');
    expect(img).toHaveAttribute('src', 'https://store.is.autonavi.com/showpic/abc');
    expect(img).toHaveAttribute('referrerpolicy', 'no-referrer');
    expect(img).toHaveAttribute('alt', 'Day 1 封面图');
    expect(screen.queryByTestId('plan-day-cover-placeholder')).toBeNull();
  });
  it('非白名单 cover_image 回退占位、不渲染 img', () => {
    render(<PlanDaySection day={{ ...day, cover_image: 'https://evil.example.com/x.jpg' }} />);
    expect(screen.queryByTestId('plan-day-cover')).toBeNull();
    expect(screen.getByTestId('plan-day-cover-placeholder')).toBeInTheDocument();
  });
  it('图片加载失败时回退占位', () => {
    render(
      <PlanDaySection day={{ ...day, cover_image: 'https://store.is.autonavi.com/showpic/abc' }} />,
    );
    fireEvent.error(screen.getByTestId('plan-day-cover'));
    expect(screen.queryByTestId('plan-day-cover')).toBeNull();
    expect(screen.getByTestId('plan-day-cover-placeholder')).toBeInTheDocument();
  });
});

describe('GenerationProgressCard（生成进度 D2）', () => {
  it('只呈现后端实际阶段，不显示推测百分比', () => {
    render(<GenerationProgressCard destination="上海" dayCount={3} progress={{
      trip_id: 'trip', run_id: 'run', stage: 'validating', seq: 3,
      occurred_at: new Date().toISOString(),
    }} />);
    expect(screen.getByText(/正在为你规划上海 3 日行程/)).toBeInTheDocument();
    expect(screen.getByText('正在校验行程')).toBeInTheDocument();
    expect(screen.queryByText('正在查询地图信息')).not.toBeInTheDocument();
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
  });

  it('等待一分钟也不会自行切换阶段', () => {
    vi.useFakeTimers();
    try {
      render(<GenerationProgressCard progress={{
        trip_id: 'trip', run_id: 'run', stage: 'generating', seq: 1,
        occurred_at: new Date().toISOString(),
      }} />);
      act(() => vi.advanceTimersByTime(60_000));
      expect(screen.getByText('正在生成行程')).toBeInTheDocument();
      expect(screen.getByText(/仍在处理中/)).toBeInTheDocument();
      expect(screen.queryByText('正在校验行程')).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});
