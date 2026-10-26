import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { KnowledgeEvals } from '@/components/internal/knowledge-evals';
import { api } from '@/lib/api';
import { needsAttention } from '@/lib/knowledge-evals';
const auth = vi.hoisted(() => ({ user: { id: 'admin' } }));
vi.mock('@/lib/auth-context', () => ({ useAuth: () => auth }));
vi.mock('@/lib/api', () => ({
  api: {
    knowledgeEvals: {
      access: vi.fn(),
      runs: vi.fn(),
      run: vi.fn(),
      review: vi.fn(),
      compare: vi.fn(),
    },
  },
}));
const run = {
  id: 'r1',
  created_at: '2026-10-20',
  report: {
    summary: { hybrid: { hit_at_5: null } },
    cases: [
      { case_id: 'pending', status: 'not_run' },
      { case_id: 'ok', status: 'scored', evidence: [{ excerpt: '官方证据原文' }] },
    ],
  },
  reviews: [],
};
beforeEach(() => {
  vi.resetAllMocks();
  auth.user = { id: 'admin' };
  vi.mocked(api.knowledgeEvals.access).mockResolvedValue({ allowed: true });
  vi.mocked(api.knowledgeEvals.runs).mockResolvedValue({
    runs: ['r1', 'r2'].map((id) => ({
      id,
      created_at: '2026-10-20',
      mode: 'retrieval',
      split: 'dev',
      case_count: 2,
      summary: {},
    })),
  });
  vi.mocked(api.knowledgeEvals.run).mockResolvedValue(run);
});
async function open() {
  render(<KnowledgeEvals />);
  await screen.findByText('r1');
  fireEvent.click(screen.getByText('r1'));
  await screen.findByText('pending ·');
}
describe('内部评测', () => {
  it('识别真实 runner 的执行错误和零命中指标，保留旧字段兼容', () => {
    for (const row of [
      { status: 'execution_error' },
      { status: 'scored', hit_at_k: 0 },
      { status: 'scored', recall_at_k: 0 },
      { status: 'error' },
      { outcome: 'execution_error' },
      { status: 'scored', hit_at_5: 0 },
      { status: 'scored', recall_at_5: 0 },
    ])
      expect(needsAttention(row)).toBe(true);
    expect(needsAttention({ status: 'scored', hit_at_k: 1, recall_at_k: 1 })).toBe(false);
    expect(needsAttention({ status: 'scored', hit_at_k: null, recall_at_k: null })).toBe(false);
  });

  it.each([
    { status: 'degraded', hit_at_k: 1, recall_at_k: 1 },
    { status: 'degraded', hit_at_k: null, recall_at_k: null },
    { status: 'scored', strategy_complete: false, hit_at_k: 1, recall_at_k: 1 },
    { status: 'scored', strategy_complete: false, hit_at_k: null, recall_at_k: null },
  ])('将降级或未完成策略的结果保留在关注筛选中：%j', (row) => {
    expect(needsAttention(row)).toBe(true);
  });

  it.each([
    { status: 'scored', strategy_complete: true, hit_at_k: 1, recall_at_k: 1 },
    { status: 'scored', strategy_complete: true, hit_at_k: null, recall_at_k: null },
  ])('正常完成的结果无需关注：%j', (row) => {
    expect(needsAttention(row)).toBe(false);
  });

  it('授权被拒时不读取报告', async () => {
    vi.mocked(api.knowledgeEvals.access).mockResolvedValue({ allowed: false });
    render(<KnowledgeEvals />);
    await screen.findByText(/没有内部评测访问权限/);
    expect(api.knowledgeEvals.runs).not.toHaveBeenCalled();
  });
  it('用户切换时清除此前授权和报告', async () => {
    const view = render(<KnowledgeEvals />);
    await screen.findByText('r1');
    fireEvent.click(screen.getByText('r1'));
    await screen.findByText('pending ·');
    vi.mocked(api.knowledgeEvals.access).mockResolvedValue({ allowed: false });
    auth.user = { id: 'ordinary' };
    view.rerender(<KnowledgeEvals />);
    expect(screen.queryByText('pending ·')).not.toBeInTheDocument();
    await screen.findByText(/没有内部评测访问权限/);
  });
  it('权限请求失败时不读取报告', async () => {
    vi.mocked(api.knowledgeEvals.access).mockRejectedValue(new Error());
    render(<KnowledgeEvals />);
    await screen.findByText(/无法验证访问权限/);
    expect(api.knowledgeEvals.runs).not.toHaveBeenCalled();
  });
  it('显示未评分语义和原文，筛选未运行', async () => {
    await open();
    expect(screen.getByText(/未运行（not_run）/)).toBeInTheDocument();
    expect(screen.getAllByText(/官方证据原文/).length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText('结果筛选'), { target: { value: 'attention' } });
    expect(screen.queryByText('ok ·')).not.toBeInTheDocument();
    expect(screen.getByText('pending ·')).toBeInTheDocument();
  });
  it('保存人工判断，不把未判断写成通过', async () => {
    vi.mocked(api.knowledgeEvals.review).mockResolvedValue({
      row_index: 0,
      reviewer_id: 'admin',
      reviewed_at: 'now',
      judgments: { citation_supported: false },
      notes: '不支持',
    });
    await open();
    expect(screen.getAllByLabelText('复核备注')[0]).toHaveAttribute('maxlength', '4000');
    fireEvent.change(screen.getAllByLabelText('引用支持结论')[0], { target: { value: 'false' } });
    fireEvent.change(screen.getAllByLabelText('复核备注')[0], { target: { value: '不支持' } });
    fireEvent.click(screen.getAllByText('保存复核')[0]);
    await screen.findByText('复核已保存');
    expect(api.knowledgeEvals.review).toHaveBeenCalledWith('r1', 0, {
      judgments: { citation_supported: false },
      notes: '不支持',
    });
  });
  it('比较显示空指标与配置不一致提示', async () => {
    vi.mocked(api.knowledgeEvals.compare).mockResolvedValue({
      comparable: false,
      warnings: ['语料版本不同'],
      metrics: [
        { strategy: 'hybrid', metric: 'hit_at_5', current: null, baseline: 0.5, delta: null },
      ],
    });
    await open();
    fireEvent.change(screen.getByLabelText('对照报告'), { target: { value: 'r2' } });
    await screen.findByText('语料版本不同');
    expect(screen.getAllByText('未评分').length).toBeGreaterThanOrEqual(2);
    await waitFor(() => expect(api.knowledgeEvals.compare).toHaveBeenCalledWith('r1', 'r2'));
  });
});
