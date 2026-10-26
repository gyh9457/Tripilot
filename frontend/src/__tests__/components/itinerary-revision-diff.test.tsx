import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ItineraryRevisionDiff } from '@/components/trips/itinerary-revision-diff';
import { api } from '@/lib/api';

vi.mock('@/lib/api', () => ({ api: { trips: { version: vi.fn(), versionDiff: vi.fn() } } }));
const scope = { day_id: 'd2', day_number: 2, date: '2026-10-02', period: 'afternoon' as const };
const changes = [
  { kind: 'replaced', before: { name: '公园', description: '室外' }, after: { name: '博物馆', description: '室内' }, changed_fields: ['name', 'description'] },
  { kind: 'added', before: null, after: { name: '美术馆' }, changed_fields: ['name'] },
  { kind: 'removed', before: { name: '步行街' }, after: null, changed_fields: ['name'] },
  { kind: 'modified', before: { name: '咖啡馆', location: { lat: 1 } }, after: { name: '咖啡馆', location: { lat: 2 } }, changed_fields: ['location'] },
];

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.trips.version).mockResolvedValue({ id: 'v2', scope, change_summary: '已更新第二天下午' } as never);
  vi.mocked(api.trips.versionDiff).mockResolvedValue({ from_version_id: 'v1', to_version_id: 'v2', scope, changes, derived_changes: [{ field: 'cover_image', day_id: 'd2', before: 'old', after: null }] } as never);
});

describe('saved itinerary revision comparison', () => {
  it('loads its own saved version only when expanded and labels actual before/after changes', async () => {
    render(<ItineraryRevisionDiff tripId="trip" versionId="v2" scope={scope} />);
    const toggle = screen.getByRole('button', { name: '查看本次差异' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(api.trips.versionDiff).not.toHaveBeenCalled();
    await userEvent.setup().click(toggle);
    expect(await screen.findByText('修改前：公园')).toBeInTheDocument();
    expect(screen.getByText('修改后：博物馆')).toBeInTheDocument();
    for (const label of ['新增', '删除', '替换', '调整']) expect(screen.getByText(label, { exact: true })).toBeInTheDocument();
    expect(screen.getByText('派生变化')).toBeInTheDocument();
    expect(screen.getByText(/封面/)).toBeInTheDocument();
    expect(screen.getByText(/位置/)).toBeInTheDocument();
    expect(screen.getByText(/第2天.*下午/)).toBeInTheDocument();
    expect(api.trips.version).toHaveBeenCalledWith('trip', 'v2', expect.any(AbortSignal));
    expect(api.trips.versionDiff).toHaveBeenCalledWith('trip', 'v2', expect.any(AbortSignal));
    toggle.focus();
    await userEvent.setup().keyboard('{Enter}');
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('修改前：公园')).not.toBeInTheDocument();
  });

  it('shows no actual change without pretending the old plan is a new result', () => {
    render(<ItineraryRevisionDiff tripId="trip" versionId="v1" noChange scope={scope} />);
    expect(screen.getByText(/无实际变化/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '查看本次差异' })).not.toBeInTheDocument();
    expect(api.trips.version).not.toHaveBeenCalled();
  });

  it('keeps a failed read retryable and does not pretend it is an empty comparison', async () => {
    vi.mocked(api.trips.versionDiff).mockRejectedValueOnce(new Error('offline'));
    render(<ItineraryRevisionDiff tripId="trip" versionId="historical-version" />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: '查看本次差异' }));
    await user.click(await screen.findByRole('button', { name: '重新读取差异' }));
    expect(await screen.findByText('修改后：博物馆')).toBeInTheDocument();
    expect(api.trips.versionDiff).toHaveBeenLastCalledWith('trip', 'historical-version', expect.any(AbortSignal));
  });

  it('discards a delayed comparison after its version identity changes', async () => {
    let resolve!: (value: never) => void;
    vi.mocked(api.trips.versionDiff).mockReturnValueOnce(new Promise(r => { resolve = r; }));
    const { rerender } = render(<ItineraryRevisionDiff tripId="trip" versionId="old" />);
    await userEvent.setup().click(screen.getByRole('button', { name: '查看本次差异' }));
    rerender(<ItineraryRevisionDiff tripId="trip" versionId="new" />);
    await act(async () => resolve({ changes: [{ kind: 'added', after: { name: '迟到旧结果' }, changed_fields: [] }], derived_changes: [] } as never));
    expect(screen.queryByText(/迟到旧结果/)).not.toBeInTheDocument();
  });
});

it('renders saved before and after source evidence as safe links', async () => {
  vi.mocked(api.trips.versionDiff).mockResolvedValue({ changes: [{ kind: 'modified', before: { name: '鼓浪屿', knowledge_evidence: [{ title: '旧指南', url: 'https://example.gov.cn/old' }] }, after: { name: '鼓浪屿', knowledge_evidence: [{ title: '新指南', url: 'https://example.gov.cn/new', publisher: '厦门文旅', excerpt: '须预约', version: 'v2' }], knowledge_unknowns: ['票价待确认'] }, changed_fields: ['knowledge_evidence', 'knowledge_unknowns'] }], derived_changes: [] } as never);
  render(<ItineraryRevisionDiff tripId="trip" versionId="v2" />);
  await userEvent.setup().click(screen.getByRole('button', { name: '查看本次差异' }));
  expect(await screen.findByRole('link', { name: '旧指南' })).toHaveAttribute('href', 'https://example.gov.cn/old');
  expect(screen.getByRole('link', { name: '新指南' })).toHaveAttribute('href', 'https://example.gov.cn/new');
  expect(screen.getByText('票价待确认')).toBeInTheDocument();
});
