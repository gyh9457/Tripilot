import { AlertCircle, BookOpen, ChevronDown } from 'lucide-react';
import type { TripItem } from '@/types';

function sourceUrl(value?: string): string | undefined {
  if (!value) return;
  try {
    const parsed = new URL(value);
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') return parsed.href;
  } catch {}
}

export function KnowledgeEvidenceDetails({
  item,
}: {
  item: Pick<TripItem, 'knowledge_evidence' | 'knowledge_unknowns'>;
}) {
  const evidence = item.knowledge_evidence ?? [];
  const unknowns = item.knowledge_unknowns ?? [];
  if (!evidence.length && !unknowns.length) return null;
  return (
    <div className="mt-2.5 space-y-2 text-xs font-normal [overflow-wrap:anywhere]">
      {unknowns.length > 0 && (
        <div className="rounded-xl bg-amber-50/85 px-3.5 py-2.5 text-amber-900">
          <p className="flex items-center gap-1.5 font-medium">
            <AlertCircle className="size-3.5 shrink-0 text-amber-700" aria-hidden="true" />
            待确认事项
          </p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {unknowns.map((unknown, index) => (
              <li key={index}>{unknown}</li>
            ))}
          </ul>
        </div>
      )}
      {evidence.length > 0 && (
        <details className="group rounded-xl bg-muted/55 text-muted-foreground">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 rounded-xl px-3.5 py-2.5 font-medium text-foreground hover:text-primary [&::-webkit-details-marker]:hidden">
            <BookOpen className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
            <span>参考来源（{evidence.length}）</span>
            <ChevronDown className="ml-auto size-3.5 shrink-0 transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
          </summary>
          <ul className="mx-3.5 divide-y divide-border/50 border-t border-border/50">
            {evidence.map((source, index) => {
              const href = sourceUrl(source.url);
              return (
                <li key={index} className="space-y-1 py-2">
                  {href ? (
                    <a
                      className="font-medium text-primary underline underline-offset-2"
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {source.title || '官方资料'}
                    </a>
                  ) : (
                    <span className="font-medium text-foreground">{source.title || '官方资料'}</span>
                  )}
                  {source.publisher && <p>发布机构：{source.publisher}</p>}
                  {href && <p className="break-all">{href}</p>}
                  {source.excerpt && <blockquote className="border-l-2 pl-2 text-foreground/80">{source.excerpt}</blockquote>}
                  <p>官方更新时间：{source.official_updated_at || '未知'}</p>
                  {source.fetched_at && <p>资料获取时间：{source.fetched_at}</p>}
                  {source.version && <p>资料版本：{source.version}</p>}
                </li>
              );
            })}
          </ul>
        </details>
      )}
    </div>
  );
}
