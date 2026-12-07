import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { TripItemCard } from '@/components/trips/trip-item-card';
import { PlanDaySection } from '@/components/trips/plan-day-section';
import type { TripItem } from '@/types';

const item = {
  id: 'i',
  type: 'activity',
  name: '鼓浪屿',
  description: '',
  location: null,
  start_time: null,
  end_time: null,
  order: 0,
  knowledge_evidence: [
    {
      title: '官方游览指南',
      publisher: '厦门文旅',
      url: 'https://example.gov.cn/guide',
      excerpt: '请提前预约',
      official_updated_at: '2026-10-01',
      fetched_at: '2026-10-02',
      version: 'v1',
    },
    { title: '不安全链接', url: 'javascript:alert(1)' },
  ],
  knowledge_unknowns: ['票价待确认'],
} as TripItem;

describe('item knowledge evidence', () => {
  for (const [name, view] of [
    ['card', () => <TripItemCard item={item} />],
    [
      'published day',
      () => <PlanDaySection day={{ id: 'd', day_number: 1, date: null, items: [item] }} />,
    ],
  ] as const) {
    it(`shows attributed evidence and unknowns in ${name}`, () => {
      render(view());
      const summary = screen.getByText('参考来源（2）');
      const sources = summary.closest('details');
      expect(sources).not.toHaveAttribute('open');
      fireEvent.click(summary);
      expect(sources).toHaveAttribute('open');
      expect(screen.getByRole('link', { name: '官方游览指南' })).toHaveAttribute(
        'href',
        'https://example.gov.cn/guide',
      );
      for (const text of ['厦门文旅', '请提前预约', '2026-10-01', 'v1', '票价待确认'])
        expect(screen.getByText(text, { exact: false })).toBeInTheDocument();
      for (const text of [
        '待确认事项',
        '发布机构：厦门文旅',
        '官方更新时间：2026-10-01',
        '官方更新时间：未知',
        '资料获取时间：2026-10-02',
        '资料版本：v1',
      ]) {
        expect(screen.getByText(text)).toBeInTheDocument();
      }
      expect(screen.queryByRole('link', { name: '不安全链接' })).not.toBeInTheDocument();
      expect(screen.queryByText(/javascript:/)).not.toBeInTheDocument();
      fireEvent.click(summary);
      expect(sources).not.toHaveAttribute('open');
    });
  }
  it('supports older items without knowledge fields', () => {
    render(
      <TripItemCard
        item={{ ...item, knowledge_evidence: undefined, knowledge_unknowns: undefined }}
      />,
    );
    expect(screen.queryByText(/参考来源|待确认事项/)).not.toBeInTheDocument();
  });
});
