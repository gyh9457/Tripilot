import { KnowledgeEvidenceDetails } from '@/components/trips/knowledge-evidence-details';
import { TripItem } from '@/types';

const typeIcons: Record<string, string> = {
  attraction: '🏛',
  restaurant: '🍽',
  transport: '🚌',
  hotel: '🏨',
  activity: '🎯',
};

export function TripItemCard({ item }: { item: TripItem }) {
  const icon = typeIcons[item.type] || '📍';

  return (
    <div className="rounded-lg border bg-card p-3">
      <div className="flex items-start gap-2">
        <span className="text-lg">{icon}</span>
        <div className="min-w-0 flex-1">
          <h5 className="font-medium">{item.name}</h5>
          {item.description && (
            <p className="mt-0.5 text-sm text-muted-foreground">{item.description}</p>
          )}
          <KnowledgeEvidenceDetails item={item} />
          {item.location && (
            <p className="mt-1 text-xs text-muted-foreground">
              📍{' '}
              {typeof item.location === 'object' && item.location !== null
                ? (item.location as Record<string, string>).address || JSON.stringify(item.location)
                : ''}
            </p>
          )}
        </div>
        {item.start_time && item.end_time && (
          <span className="shrink-0 text-xs text-muted-foreground">
            {item.start_time} - {item.end_time}
          </span>
        )}
      </div>
    </div>
  );
}
