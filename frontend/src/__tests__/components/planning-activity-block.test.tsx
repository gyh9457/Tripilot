import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PlanningActivityBlock } from '@/components/trips/planning-activity-block';
import type { ActivityEntry, PlanningRun } from '@/lib/planning-activity';
const run = { run_id: 'r', state: 'running', history_availability: 'partial' } as PlanningRun;
const entry = {
  activity_id: 'a',
  seq: 2,
  code: 'place_search',
  state: 'succeeded',
  subject: '<script>地点</script>',
  summary: '成功读取地点信息',
  started_at: '2026-10-16T00:00:00Z',
  occurred_at: '2026-10-16T00:00:10Z',
} as ActivityEntry;
describe('PlanningActivityBlock', () => {
  afterEach(() => vi.useRealTimers());
  it('supports keyboard expansion, plain text summaries, and one automatic terminal collapse', async () => {
    const load = vi.fn();
    const user = userEvent.setup();
    const { rerender } = render(
      <PlanningActivityBlock run={run} entries={[entry]} onExpand={load} />,
    );
    const button = screen.getByRole('button', { name: /正在规划/ });
    button.focus();
    await user.keyboard('{Enter}');
    expect(button).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('成功读取地点信息')).toBeVisible();
    expect(screen.getByText('<script>地点</script>')).toBeVisible();
    rerender(
      <PlanningActivityBlock
        run={{ ...run, state: 'succeeded', history_availability: 'available' }}
        entries={[entry]}
        onExpand={load}
      />,
    );
    expect(screen.getByRole('button', { name: /规划已完成/ })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
    await user.click(screen.getByRole('button', { name: /规划已完成/ }));
    rerender(
      <PlanningActivityBlock
        run={{ ...run, state: 'succeeded', history_availability: 'available' }}
        entries={[entry]}
        onExpand={load}
      />,
    );
    expect(screen.getByRole('button', { name: /规划已完成/ })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
  });
  it('uses the running server timestamp and stops all waiting UI on cancellation', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-10-16T00:00:40Z'));
    const { rerender } = render(
      <PlanningActivityBlock run={run} entries={[{ ...entry, state: 'running' }]} />,
    );
    expect(screen.getByText(/已等待 40s/)).toHaveTextContent('仍在处理中');
    rerender(
      <PlanningActivityBlock run={run} entries={[{ ...entry, state: 'running' }]} stopped />,
    );
    act(() => vi.advanceTimersByTime(5000));
    expect(screen.getByRole('button', { name: /规划过程/ })).toBeVisible();
    expect(screen.queryByText(/已等待/)).not.toBeInTheDocument();
    expect(screen.queryByText(/部分过程未记录/)).not.toBeInTheDocument();
  });
  it('returns to the active phase after a query finishes', () => {
    render(
      <PlanningActivityBlock
        run={run}
        entries={[
          {
            ...entry,
            activity_id: 'phase',
            seq: 1,
            code: 'generating',
            state: 'running',
            subject: undefined,
          },
          { ...entry, seq: 3, state: 'succeeded' },
        ]}
      />,
    );
    expect(screen.getByText('正在生成行程', { selector: 'p.font-medium' })).toBeVisible();
    expect(screen.queryByText(/正在搜索地点/)).not.toBeInTheDocument();
  });
  it('distinguishes legacy, partial and retryable read errors', async () => {
    const user = userEvent.setup();
    const retry = vi.fn();
    const { rerender } = render(
      <PlanningActivityBlock
        run={{ ...run, state: 'failed' }}
        entries={[]}
        error
        onExpand={retry}
      />,
    );
    await user.click(screen.getByRole('button', { name: /规划过程/ }));
    expect(screen.getByText('部分过程未记录')).toBeVisible();
    await user.click(screen.getByRole('button', { name: '重新读取过程' }));
    expect(retry).toHaveBeenCalledTimes(2);
    rerender(
      <PlanningActivityBlock
        run={{ ...run, state: 'succeeded', history_availability: 'legacy' }}
        entries={[]}
      />,
    );
    expect(screen.getByText('没有可回看的过程记录')).toBeVisible();
  });
  it('groups consecutive tools with identical public facts while retaining keyboard-accessible records', async () => {
    const user = userEvent.setup();
    render(
      <PlanningActivityBlock
        run={{ ...run, state: 'succeeded' }}
        entries={[
          { ...entry, kind: 'tool', activity_id: 'a' },
          { ...entry, kind: 'tool', activity_id: 'b', seq: 4 },
          { ...entry, kind: 'tool', activity_id: 'c', seq: 6, state: 'failed' },
          { ...entry, kind: 'tool', activity_id: 'd', seq: 8 },
        ]}
      />,
    );
    await user.click(screen.getByRole('button', { name: /规划已完成/ }));
    const group = screen.getByText('同类活动 2 次');
    const disclosure = group.closest('details')!;
    expect(disclosure).not.toHaveAttribute('open');
    const summary = disclosure.querySelector('summary')!;
    summary.focus();
    await user.keyboard('{Enter}');
    // jsdom does not implement the native summary keyboard default; click exercises disclosure.
    await user.click(summary);
    expect(disclosure).toHaveAttribute('open');
    expect(disclosure.querySelectorAll('li')).toHaveLength(2);
    const process = screen.getByTestId('planning-activity-block');
    expect(process.querySelectorAll('ol li')).toHaveLength(5);
    expect(process.querySelectorAll('ol li:not(:has(li))')).toHaveLength(4);
    expect(screen.getAllByText('成功读取地点信息')).toHaveLength(4);
    expect(screen.getByText('未取得有效信息')).toBeVisible();
    expect(screen.getAllByText('同类活动 2 次')).toHaveLength(1);
  });
});

it('shows map source and persisted query time only for real tool activities', async () => {
  const { container } = render(
    <PlanningActivityBlock
      run={{ ...run, state: 'succeeded' }}
      entries={[
        { ...entry, kind: 'tool', activity_id: 'tool' },
        { ...entry, kind: 'fallback', code: 'map_unavailable', activity_id: 'fallback', seq: 3 },
      ]}
    />,
  );
  await userEvent.setup().click(screen.getByRole('button', { name: /规划已完成/ }));
  const source = screen.getByText('来源：高德地图');
  const toolRow = source.closest('li')!;
  expect(toolRow.querySelector('time')).toHaveAttribute('datetime', entry.started_at);
  expect(toolRow).toHaveTextContent(`查询时间：${entry.started_at}`);
  const fallbackRow = screen.getByText(/地图信息查询不可用/).closest('li')!;
  expect(fallbackRow).not.toHaveTextContent('高德地图');
  expect(fallbackRow.querySelector('time')).toBeNull();
  expect(container.querySelectorAll('time')).toHaveLength(1);
});

it('uses occurred_at when a tool has no separate start timestamp', () => {
  const { container } = render(
    <PlanningActivityBlock
      run={run}
      entries={[{ ...entry, kind: 'tool', started_at: undefined }]}
    />,
  );
  expect(container.querySelector('time')).toHaveAttribute('datetime', entry.occurred_at);
});
