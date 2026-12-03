import { KnowledgeEvidenceDetails } from '@/components/trips/knowledge-evidence-details';
import { TripItem } from '@/types';

const typeIcons: Record<string, string> = {
  attraction: '🏛',
  restaurant: '🍽',
  transport: '🚌',
  hotel: '🏨',
  activity: '🎯',
};

export function TripItemCard({ item, timeline = false }: { item: TripItem; timeline?: boolean }) {
  const icon = typeIcons[item.type] || '📍';
  const address = typeof item.location?.address === 'string' ? item.location.address.trim() : '';

  return (
    <div className={`rounded-lg border bg-card p-3 ${timeline ? 'max-md:rounded-none max-md:border-0 max-md:bg-transparent max-md:px-0' : ''}`}>
      <div className="flex items-start gap-2 max-md:flex-wrap">
        <span aria-hidden="true" className={`text-lg ${timeline ? 'max-md:hidden' : ''}`}>{icon}</span>
        <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
          <h5 className="font-medium max-md:font-semibold">{item.name}</h5>
          {item.description && (
            <p className="mt-0.5 text-sm text-muted-foreground">{item.description}</p>
          )}
          <KnowledgeEvidenceDetails item={item} />
          {item.location && (
            <p className={`mt-1 text-xs text-muted-foreground ${timeline && !address ? 'max-md:hidden' : ''}`}>
              📍 {address || JSON.stringify(item.location)}
            </p>
          )}
        </div>
        {item.start_time && item.end_time && (
          <span className={`shrink-0 text-xs text-muted-foreground ${timeline ? 'max-md:hidden' : 'max-md:w-full max-md:pl-7'}`}>
            {item.start_time} - {item.end_time}
          </span>
        )}
      </div>
    </div>
  );
}
