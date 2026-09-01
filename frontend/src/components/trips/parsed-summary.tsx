'use client';

import { useState, type ReactNode } from 'react';
import type { ParsedRequirement, Preferences } from '@/types';

const BUDGET_OPTIONS = [
  { value: 'budget', label: '经济' },
  { value: 'medium', label: '中等' },
  { value: 'luxury', label: '高端' },
];
const PACE_OPTIONS = [
  { value: 'relaxed', label: '悠闲' },
  { value: 'moderate', label: '适中' },
  { value: 'intensive', label: '紧凑' },
];

interface ParsedSummaryProps {
  parsed: ParsedRequirement;
  onChange: (next: ParsedRequirement) => void;
  onConfirm: () => void;
  submitting: boolean;
}

function Field({
  label,
  missing,
  children,
}: {
  label: string;
  missing?: boolean;
  children: ReactNode;
}) {
  return (
    <div
      className={
        missing
          ? 'rounded-md border border-destructive p-3'
          : 'rounded-md border p-3'
      }
    >
      <div className="mb-2 flex items-center gap-2">
        <span className="text-sm font-medium">{label}</span>
        {missing && <span className="text-xs text-destructive">待补全</span>}
      </div>
      {children}
    </div>
  );
}

function ChipList({
  items,
  onChange,
  placeholder,
}: {
  items: string[];
  onChange: (next: string[]) => void;
  placeholder: string;
}) {
  const [draft, setDraft] = useState('');
  function add() {
    const value = draft.trim();
    if (!value) return;
    onChange([...items, value]);
    setDraft('');
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      {items.map((item, i) => (
        <span key={`${item}-${i}`} className="rounded-full bg-muted px-2 py-0.5 text-xs">
          {item}
          <button
            type="button"
            className="ml-1 text-muted-foreground"
            aria-label={`移除 ${item}`}
            onClick={() => onChange(items.filter((_, idx) => idx !== i))}
          >
            ×
          </button>
        </span>
      ))}
      <input
        className="rounded border px-2 py-0.5 text-xs"
        placeholder={placeholder}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            add();
          }
        }}
      />
    </div>
  );
}

function OptionGroup({
  value,
  options,
  onChange,
}: {
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          onClick={() => onChange(opt.value)}
          className={
            value === opt.value
              ? 'rounded-full bg-primary px-3 py-1 text-xs text-primary-foreground'
              : 'rounded-full border px-3 py-1 text-xs text-muted-foreground'
          }
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}

/**
 * 缺失项由当前字段值推导,而非复用 `/parse` 返回的 `missing_required`:
 * 后者是解析时刻的快照,用户补全后不会更新,会导致"补全了但仍禁用"。
 */
export function getMissingTokens(parsed: ParsedRequirement): string[] {
  const missing: string[] = [];
  if (!parsed.destination?.city.trim()) missing.push('destination');
  if (!parsed.date_range?.start_date || !parsed.date_range?.end_date) {
    missing.push('date_range');
  }
  return missing;
}

function missingLabel(token: string): string {
  if (token === 'destination') return '目的地';
  if (token === 'date_range') return '日期';
  return token;
}

export function ParsedSummary({ parsed, onChange, onConfirm, submitting }: ParsedSummaryProps) {
  const missing = getMissingTokens(parsed);
  const incomplete = missing.length > 0;
  const destMissing = missing.includes('destination');
  const dateMissing = missing.includes('date_range');

  function patch(partial: Partial<ParsedRequirement>) {
    onChange({ ...parsed, ...partial });
  }
  function patchPreferences(partial: Partial<Preferences>) {
    patch({ preferences: { ...parsed.preferences, ...partial } });
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border p-4">
      <h3 className="font-medium">需求摘要</h3>

      {incomplete && (
        <p className="text-sm text-destructive">
          请先补全：{missing.map(missingLabel).join('、')}
        </p>
      )}

      <Field label="目的地" missing={destMissing}>
        <div className="grid grid-cols-3 gap-2">
          <input
            className="rounded border px-2 py-1 text-sm"
            placeholder="城市"
            value={parsed.destination?.city ?? ''}
            onChange={(e) =>
              patch({
                destination: {
                  city: e.target.value,
                  country: parsed.destination?.country ?? '',
                  region: parsed.destination?.region ?? null,
                },
              })
            }
          />
          <input
            className="rounded border px-2 py-1 text-sm"
            placeholder="国家"
            value={parsed.destination?.country ?? ''}
            onChange={(e) =>
              patch({
                destination: {
                  city: parsed.destination?.city ?? '',
                  country: e.target.value,
                  region: parsed.destination?.region ?? null,
                },
              })
            }
          />
          <input
            className="rounded border px-2 py-1 text-sm"
            placeholder="地区(可选)"
            value={parsed.destination?.region ?? ''}
            onChange={(e) =>
              patch({
                destination: {
                  city: parsed.destination?.city ?? '',
                  country: parsed.destination?.country ?? '',
                  region: e.target.value || null,
                },
              })
            }
          />
        </div>
      </Field>

      <Field label="日期" missing={dateMissing}>
        <div className="grid grid-cols-2 gap-2">
          <input
            type="date"
            className="rounded border px-2 py-1 text-sm"
            value={parsed.date_range?.start_date ?? ''}
            onChange={(e) =>
              patch({
                date_range: {
                  start_date: e.target.value,
                  end_date: parsed.date_range?.end_date ?? '',
                },
              })
            }
          />
          <input
            type="date"
            className="rounded border px-2 py-1 text-sm"
            value={parsed.date_range?.end_date ?? ''}
            onChange={(e) =>
              patch({
                date_range: {
                  start_date: parsed.date_range?.start_date ?? '',
                  end_date: e.target.value,
                },
              })
            }
          />
        </div>
      </Field>

      <Field label="兴趣">
        <ChipList
          items={parsed.preferences.interests}
          placeholder="添加兴趣后回车"
          onChange={(interests) => patchPreferences({ interests })}
        />
      </Field>

      <Field label="预算">
        <OptionGroup
          value={parsed.preferences.budget_level}
          options={BUDGET_OPTIONS}
          onChange={(budget_level) => patchPreferences({ budget_level })}
        />
      </Field>

      <details className="rounded-md border p-3">
        <summary className="cursor-pointer text-sm font-medium">高级选项</summary>
        <div className="mt-3 flex flex-col gap-3">
          <Field label="节奏">
            <OptionGroup
              value={parsed.preferences.pace}
              options={PACE_OPTIONS}
              onChange={(pace) => patchPreferences({ pace })}
            />
          </Field>
          <Field label="住宿类型">
            <input
              className="rounded border px-2 py-1 text-sm"
              placeholder="如 酒店 / 民宿"
              value={parsed.preferences.accommodation_type ?? ''}
              onChange={(e) =>
                patchPreferences({ accommodation_type: e.target.value || null })
              }
            />
          </Field>
          <Field label="旅行同伴">
            <ChipList
              items={parsed.travelers}
              placeholder="添加同伴后回车"
              onChange={(travelers) => patch({ travelers })}
            />
          </Field>
          <Field label="限制">
            <ChipList
              items={parsed.constraints}
              placeholder="添加限制后回车"
              onChange={(constraints) => patch({ constraints })}
            />
          </Field>
          <Field label="必去">
            <ChipList
              items={parsed.must_visit}
              placeholder="添加必去后回车"
              onChange={(must_visit) => patch({ must_visit })}
            />
          </Field>
        </div>
      </details>

      <button
        type="button"
        disabled={incomplete || submitting}
        onClick={onConfirm}
        className="w-full rounded-md bg-primary py-2 text-sm font-medium text-primary-foreground disabled:opacity-50"
      >
        {submitting ? '正在生成…' : '确认生成行程'}
      </button>
    </div>
  );
}
