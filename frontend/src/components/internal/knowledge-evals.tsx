'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';
import { useAuth } from '@/lib/auth-context';
import {
  metricValue,
  needsAttention,
  type EvalRun,
  type EvalRunSummary,
  type EvalComparison,
  type EvalReview,
  type Judgments,
} from '@/lib/knowledge-evals';

const inputStyle = 'rounded-lg border border-border bg-background px-3 py-2 text-sm';
const labels = {
  citation_supported: '引用支持结论',
  rules_satisfied: '旅行规则满足',
  unknowns_visible: '不确定性已说明',
  outside_scope_preserved: '修改范围外已保留',
} as const;
function JsonDetails({ title, value }: { title: string; value: unknown }) {
  return (
    <details className="rounded-lg border border-border p-3">
      <summary className="cursor-pointer text-sm font-medium">{title}</summary>
      <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-all text-xs leading-6">
        {JSON.stringify(value ?? null, null, 2)}
      </pre>
    </details>
  );
}
function SummaryMetrics({ value }: { value: unknown }) {
  if (!value || typeof value !== 'object')
    return <p className="text-sm text-muted-foreground">尚无自动指标</p>;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {Object.entries(value).map(([strategy, metrics]) => (
        <div key={strategy} className="rounded-lg border border-border p-3">
          <h3 className="mb-2 text-sm font-medium">{strategy}</h3>
          {metrics && typeof metrics === 'object' ? (
            <dl className="space-y-1 text-xs">
              {Object.entries(metrics).map(([metric, score]) => (
                <div key={metric} className="flex justify-between gap-3">
                  <dt className="text-muted-foreground">{metric}</dt>
                  <dd>{metricValue(score)}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-sm">{metricValue(metrics)}</p>
          )}
        </div>
      ))}
    </div>
  );
}
function ReviewForm({
  runId,
  index,
  review,
  onSaved,
}: {
  runId: string;
  index: number;
  review?: EvalReview;
  onSaved: (review: EvalReview) => void;
}) {
  const [judgments, setJudgments] = useState<Judgments>(review?.judgments ?? {});
  const [notes, setNotes] = useState(review?.notes ?? '');
  const [status, setStatus] = useState('');
  const [saving, setSaving] = useState(false);
  return (
    <form
      className="mt-4 grid gap-3 border-t border-border pt-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setSaving(true);
        setStatus('');
        try {
          onSaved(await api.knowledgeEvals.review(runId, index, { judgments, notes }));
          setStatus('复核已保存');
        } catch {
          setStatus('保存失败，请重试');
        } finally {
          setSaving(false);
        }
      }}
    >
      <p className="text-sm font-medium">人工复核 · 与自动指标分开记录</p>
      <div className="grid gap-3 sm:grid-cols-2">
        {Object.entries(labels).map(([key, label]) => (
          <label key={key} className="flex items-center justify-between gap-2 text-sm">
            {label}
            <select
              aria-label={label}
              className={inputStyle}
              value={
                judgments[key as keyof Judgments] === true
                  ? 'true'
                  : judgments[key as keyof Judgments] === false
                    ? 'false'
                    : ''
              }
              onChange={(e) =>
                setJudgments({
                  ...judgments,
                  [key]: e.target.value === '' ? null : e.target.value === 'true',
                })
              }
            >
              <option value="">未判断</option>
              <option value="true">满足</option>
              <option value="false">不满足</option>
            </select>
          </label>
        ))}
      </div>
      <label className="grid gap-2 text-sm">
        复核备注
        <textarea
          className={inputStyle}
          value={notes}
          maxLength={4000}
          onChange={(e) => setNotes(e.target.value)}
        />
      </label>
      <div className="flex items-center gap-3">
        <button
          disabled={saving}
          className="rounded-lg bg-primary px-4 py-2 text-sm text-primary-foreground disabled:opacity-50"
        >
          {saving ? '正在保存…' : '保存复核'}
        </button>
        <span role="status" className="text-sm">
          {status}
        </span>
      </div>
      {review && (
        <p className="text-xs text-muted-foreground">
          最近复核：{review.reviewer_id} · {review.reviewed_at}
        </p>
      )}
    </form>
  );
}
export function KnowledgeEvals() {
  const { user } = useAuth();
  return user ? <EvaluationConsole key={user.id} /> : null;
}
function EvaluationConsole() {
  const { user } = useAuth();
  const userId = user?.id;
  const [access, setAccess] = useState<'loading' | 'allowed' | 'denied' | 'error'>('loading');
  const [runs, setRuns] = useState<EvalRunSummary[]>([]);
  const [run, setRun] = useState<EvalRun | null>(null);
  const [baseline, setBaseline] = useState('');
  const [comparison, setComparison] = useState<EvalComparison | null>(null);
  const [filter, setFilter] = useState('all');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const epoch = useRef(0);
  useEffect(() => {
    let current = true;
    if (!userId) return;
    void api.knowledgeEvals
      .access()
      .then(async ({ allowed }) => {
        if (!current) return;
        setAccess(allowed ? 'allowed' : 'denied');
        if (allowed) {
          const data = await api.knowledgeEvals.runs();
          if (current) setRuns(data.runs);
        }
      })
      .catch(() => {
        if (current) setAccess('error');
      });
    return () => {
      current = false;
    };
  }, [userId]);
  if (!user) return null;
  if (access !== 'allowed')
    return (
      <main className="mx-auto max-w-5xl p-8">
        <Link href="/" className="text-sm text-primary">
          返回旅行规划
        </Link>
        <h1 className="mt-8 text-2xl font-semibold">旅行知识评测</h1>
        <p role="status" className="mt-4 text-muted-foreground">
          {access === 'loading'
            ? '正在验证权限…'
            : access === 'denied'
              ? '没有内部评测访问权限。请联系管理员。'
              : '无法验证访问权限，请稍后重试。'}
        </p>
      </main>
    );
  const rows = run?.report.cases ?? [];
  return (
    <main className="mx-auto max-w-7xl space-y-6 p-6 lg:p-10">
      <header className="space-y-3">
        <Link href="/" className="text-sm text-primary">
          ← 返回旅行规划
        </Link>
        <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground">
          Internal · Knowledge evaluation
        </p>
        <h1 className="text-3xl font-semibold tracking-tight">旅行知识评测</h1>
        <p className="max-w-3xl text-sm leading-6 text-muted-foreground">
          查看自动评测、比较版本并逐例复核。未运行（not_run）和未评分（null）均不代表通过；页面不会启动模型调用。
        </p>
      </header>
      <div className="grid items-start gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
        <aside className="space-y-3 rounded-xl border border-border bg-card p-4">
          <h2 className="font-semibold">运行记录</h2>
          {runs.length === 0 && (
            <p className="text-sm text-muted-foreground">暂无已发布报告。请使用 CLI 发布。</p>
          )}
          {runs.map((item) => (
            <button
              key={item.id}
              className={`w-full rounded-lg border p-3 text-left text-sm ${run?.id === item.id ? 'border-primary bg-primary/5' : 'border-border hover:bg-muted'}`}
              onClick={async () => {
                const ticket = ++epoch.current;
                setRun(null);
                setComparison(null);
                setBaseline('');
                setError('');
                setLoading(true);
                try {
                  const data = await api.knowledgeEvals.run(item.id);
                  if (ticket === epoch.current) setRun(data);
                } catch {
                  if (ticket === epoch.current) setError('无法读取报告');
                } finally {
                  if (ticket === epoch.current) setLoading(false);
                }
              }}
            >
              <span className="block font-medium">
                {item.mode} · {item.split} · {item.case_count} 条
              </span>
              <span className="mt-1 block text-xs text-muted-foreground">{item.created_at}</span>
              <span className="mt-1 block truncate text-xs text-muted-foreground">{item.id}</span>
            </button>
          ))}
        </aside>
        <section className="min-w-0 space-y-5">
          {error && (
            <p role="alert" className="text-destructive">
              {error}
            </p>
          )}
          {loading && <p role="status">正在读取报告…</p>}
          {!run && !loading && <p className="p-8 text-muted-foreground">选择运行记录查看结果。</p>}
          {run && (
            <>
              <div className="rounded-xl border border-border bg-card p-5">
                <h2 className="font-semibold">报告概览</h2>
                <p className="mt-2 break-all text-xs text-muted-foreground">
                  {run.id} · {run.created_at}
                </p>
                <div className="mt-4 space-y-3">
                  <SummaryMetrics value={run.report.summary} />
                  <JsonDetails
                    title="版本与配置"
                    value={Object.fromEntries(
                      Object.entries(run.report).filter(
                        ([key]) => !['cases', 'summary'].includes(key),
                      ),
                    )}
                  />
                </div>
              </div>
              <div className="space-y-3 rounded-xl border border-border bg-card p-5">
                <label className="grid gap-2 text-sm font-medium">
                  对照报告
                  <select
                    aria-label="对照报告"
                    className={inputStyle}
                    value={baseline}
                    onChange={async (e) => {
                      const id = e.target.value;
                      setBaseline(id);
                      setComparison(null);
                      const ticket = ++epoch.current;
                      if (!id) return;
                      try {
                        const data = await api.knowledgeEvals.compare(run.id, id);
                        if (ticket === epoch.current) setComparison(data);
                      } catch {
                        if (ticket === epoch.current) setError('比较失败');
                      }
                    }}
                  >
                    <option value="">选择基线</option>
                    {runs
                      .filter((item) => item.id !== run.id)
                      .map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.created_at} · {item.mode} · {item.id}
                        </option>
                      ))}
                  </select>
                </label>
                {comparison && (
                  <>
                    <p className="text-sm">
                      {comparison.comparable ? '配置可比较' : '配置存在差异，不能直接判断优劣'}
                    </p>
                    {comparison.warnings.map((warning, index) => (
                      <p key={index} className="text-sm text-destructive">
                        {warning}
                      </p>
                    ))}
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-sm">
                        <thead>
                          <tr>
                            {['策略 / 指标', '当前', '基线', '差值'].map((text) => (
                              <th key={text} className="p-2">
                                {text}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {comparison.metrics.map((metric, index) => (
                            <tr key={index} className="border-t border-border">
                              <td className="p-2">
                                {metric.strategy} / {metric.metric}
                              </td>
                              <td className="p-2">{metricValue(metric.current)}</td>
                              <td className="p-2">{metricValue(metric.baseline)}</td>
                              <td className="p-2">{metricValue(metric.delta)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}
              </div>
              <div className="flex items-center justify-between">
                <h2 className="font-semibold">逐例结果 · {rows.length} 条</h2>
                <select
                  aria-label="结果筛选"
                  className={inputStyle}
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  <option value="all">全部结果</option>
                  <option value="attention">失败 / 拒绝 / 未运行</option>
                  <option value="unreviewed">尚未人工复核</option>
                </select>
              </div>
              {rows.map((row, index) => {
                const review = run.reviews.find((item) => item.row_index === index);
                if (
                  (filter === 'attention' && !needsAttention(row)) ||
                  (filter === 'unreviewed' && review)
                )
                  return null;
                return (
                  <article
                    key={`${run.id}:${index}`}
                    className="space-y-3 rounded-xl border border-border bg-card p-5"
                  >
                    <div className="flex flex-wrap justify-between gap-2">
                      <h3 className="font-medium">
                        {String(row.case_id ?? `案例 ${index + 1}`)} ·{' '}
                        {String(row.strategy ?? row.mode ?? '')}
                      </h3>
                      <span className="text-xs text-muted-foreground">
                        {String(row.status ?? row.outcome ?? '状态未提供')}
                      </span>
                    </div>
                    {typeof row.query === 'string' && (
                      <p className="text-sm leading-6">{row.query}</p>
                    )}
                    {typeof row.reason === 'string' && (
                      <p className="text-sm text-muted-foreground">{row.reason}</p>
                    )}
                    <JsonDetails
                      title="检索证据与原文"
                      value={row.evidence ?? row.evidence_sources}
                    />
                    <JsonDetails title="生成结果与逐例指标" value={row} />
                    <ReviewForm
                      key={`${run.id}:${index}`}
                      runId={run.id}
                      index={index}
                      review={review}
                      onSaved={(saved) =>
                        setRun((current) =>
                          current?.id === run.id
                            ? {
                                ...current,
                                reviews: [
                                  ...current.reviews.filter(
                                    (item) => item.row_index !== saved.row_index,
                                  ),
                                  saved,
                                ],
                              }
                            : current,
                        )
                      }
                    />
                  </article>
                );
              })}
            </>
          )}
        </section>
      </div>
    </main>
  );
}
