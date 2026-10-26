'use client';

import { useEffect, useId, useState } from 'react';
import { KnowledgeEvidenceDetails } from '@/components/trips/knowledge-evidence-details';
import type { TripItem } from '@/types';
import { api } from '@/lib/api';
import type { ItineraryChange, ItineraryVersion, ItineraryVersionDiff, RevisionScope } from '@/types';

const PERIOD_LABELS = { day: '全天', morning: '上午', afternoon: '下午', evening: '晚上' };
const CHANGE_LABELS = { added: '新增', removed: '删除', replaced: '替换', modified: '调整' };
const FIELD_LABELS: Record<string, string> = {
  name: '名称', type: '类别', description: '描述', location: '位置',
  start_time: '开始时间', end_time: '结束时间', order: '排序',
  cover_image: '封面', updated_at: '更新时间', day_id: '日期',
};

export function revisionScopeLabel(scope?: RevisionScope | null): string {
  if (!scope) return '';
  return `${scope.day_number ? `第${scope.day_number}天` : scope.date ?? ''}${scope.period ? PERIOD_LABELS[scope.period] : ''}${scope.hotel_replacement ? '酒店' : ''}`;
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined) return '无';
  return typeof value === 'object' ? JSON.stringify(value) : String(value);
}

function Change({ change }: { change: ItineraryChange }) {
  return <li className="space-y-1 border-l-2 border-border pl-3">
    <p><strong>{CHANGE_LABELS[change.kind]}</strong>{change.day_number ? ` · 第${change.day_number}天` : ''}</p>
    {change.before?.name !== undefined && <p>修改前：{String(change.before.name)}</p>}
    {change.after?.name !== undefined && <p>修改后：{String(change.after.name)}</p>}
    {change.changed_fields.some(field => field === 'knowledge_evidence' || field === 'knowledge_unknowns') && <>
      {change.before && <div><p>修改前依据</p><KnowledgeEvidenceDetails item={change.before as Partial<TripItem>} /></div>}
      {change.after && <div><p>修改后依据</p><KnowledgeEvidenceDetails item={change.after as Partial<TripItem>} /></div>}
    </>}
    {change.changed_fields.filter(field => field !== 'knowledge_evidence' && field !== 'knowledge_unknowns').map(field => <p key={field} className="text-xs text-muted-foreground">
      {FIELD_LABELS[field] ?? field}：{displayValue(change.before?.[field])} → {displayValue(change.after?.[field])}
    </p>)}
  </li>;
}

export function ItineraryRevisionDiff(props: { tripId: string; versionId: string; noChange?: boolean; scope?: RevisionScope | null }) {
  // A new identity owns a fresh request and disclosure state.
  return <SavedRevisionDiff key={`${props.tripId}:${props.versionId}`} {...props} />;
}

function SavedRevisionDiff({ tripId, versionId, noChange, scope }: { tripId: string; versionId: string; noChange?: boolean; scope?: RevisionScope | null }) {
  const regionId = useId();
  const [expanded, setExpanded] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [saved, setSaved] = useState<{ version: ItineraryVersion; diff: ItineraryVersionDiff } | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!expanded || saved || noChange) return;
    const controller = new AbortController();
    Promise.all([api.trips.version(tripId, versionId, controller.signal), api.trips.versionDiff(tripId, versionId, controller.signal)])
      .then(([version, diff]) => { if (!controller.signal.aborted) { setSaved({ version, diff }); setError(false); } })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [expanded, saved, noChange, tripId, versionId, attempt]);

  return <section className="space-y-2 pb-4 text-sm" aria-label="本次行程修改">
    {revisionScopeLabel(scope ?? saved?.version.scope) && <p>修改范围：{revisionScopeLabel(scope ?? saved?.version.scope)}</p>}
    {noChange ? <p>无实际变化，继续使用原方案。</p> : <>
      <button type="button" className="text-primary underline" aria-expanded={expanded} aria-controls={regionId} onClick={() => setExpanded(value => !value)}>查看本次差异</button>
      {expanded && <div id={regionId} role="region" aria-label="本次差异" className="space-y-3">
        {error ? <p role="status">差异暂时无法读取。<button type="button" className="text-primary underline" onClick={() => { setError(false); setAttempt(value => value + 1); }}>重新读取差异</button></p> : !saved ? <p role="status">正在读取已保存的差异…</p> : <>
          <p>{saved.version.change_summary}</p>
          <p>{saved.diff.baseline ? '这是基线版本。' : `共 ${saved.diff.changes.length} 项内容变化。`}</p>
          <ul className="space-y-3">{saved.diff.changes.map((change, index) => <Change key={index} change={change} />)}</ul>
          {saved.diff.derived_changes.length > 0 && <><p className="font-medium">派生变化</p><ul className="space-y-3">{saved.diff.derived_changes.map((change, index) => <li key={index} className="text-xs text-muted-foreground">{FIELD_LABELS[change.field] ?? change.field}：{displayValue(change.before)} → {displayValue(change.after)}</li>)}</ul></>}
        </>}
      </div>}
    </>}
  </section>;
}
