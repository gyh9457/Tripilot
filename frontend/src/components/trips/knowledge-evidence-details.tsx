import type { KnowledgeEvidence, TripItem } from '@/types';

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
    <div className="mt-2 space-y-1 text-xs font-normal text-muted-foreground">
      {evidence.length > 0 && (
        <details>
          <summary className="cursor-pointer">参考来源（{evidence.length}）</summary>
          <ul className="mt-1 space-y-2">
            {evidence.map((source: KnowledgeEvidence, index) => {
              const href = sourceUrl(source.url);
              return (
                <li key={index}>
                  {href ? (
                    <a
                      className="text-primary underline"
                      href={href}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {source.title || '官方资料'}
                    </a>
                  ) : (
                    <span>{source.title || '官方资料'}</span>
                  )}
                  {source.publisher && <p>发布机构：{source.publisher}</p>}
                  {href && <p className="break-all">{href}</p>}
                  {source.excerpt && <blockquote>{source.excerpt}</blockquote>}
                  <p>官方更新时间：{source.official_updated_at || '未知'}</p>
                  {source.fetched_at && <p>资料获取时间：{source.fetched_at}</p>}
                  {source.version && <p>资料版本：{source.version}</p>}
                </li>
              );
            })}
          </ul>
        </details>
      )}
      {unknowns.length > 0 && (
        <div>
          <p>待确认事项</p>
          <ul>
            {unknowns.map((unknown, index) => (
              <li key={index}>{unknown}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
