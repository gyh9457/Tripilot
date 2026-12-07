import { BedDouble, Compass, Landmark, MapPin, TrainFront, Utensils } from 'lucide-react';
import { KnowledgeEvidenceDetails } from '@/components/trips/knowledge-evidence-details';
import type { TripItem } from '@/types';

const itemTypes = new Map([
  ['attraction', { label: '景点', Icon: Landmark, style: 'bg-blue-50 text-blue-700' }],
  ['restaurant', { label: '餐饮', Icon: Utensils, style: 'bg-amber-50 text-amber-700' }],
  ['transport', { label: '交通', Icon: TrainFront, style: 'bg-slate-100 text-slate-700' }],
  ['hotel', { label: '住宿', Icon: BedDouble, style: 'bg-indigo-50 text-indigo-700' }],
  ['activity', { label: '体验', Icon: Compass, style: 'bg-emerald-50 text-emerald-700' }],
]);

const defaultType = {
  label: '行程',
  Icon: MapPin,
  style: 'bg-secondary text-secondary-foreground',
};

export function TripItemCard({ item }: { item: TripItem }) {
  const { Icon, label, style } = itemTypes.get(item.type) ?? defaultType;
  const { address, name } = item.location ?? {};
  const readableAddress =
    (typeof address === 'string' && address.trim()) || (typeof name === 'string' && name.trim());

  return (
    <div className="flex min-w-0 items-start gap-2.5">
      <span aria-hidden="true" className={`grid size-8 shrink-0 place-items-center rounded-xl ${style}`}>
        <Icon className="size-4" />
      </span>
      <div className="min-w-0 flex-1 pt-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <h4 className="min-w-0 text-[15px] leading-snug font-semibold text-foreground">{item.name}</h4>
          <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${style}`}>
            {label}
          </span>
        </div>
        {item.description && (
          <p className="mt-1.5 text-[13.5px] leading-relaxed text-foreground/72">{item.description}</p>
        )}
        {readableAddress && (
          <p className="mt-2 flex items-start gap-1 text-xs text-muted-foreground">
            <MapPin className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span className="min-w-0">{readableAddress}</span>
          </p>
        )}
        <KnowledgeEvidenceDetails item={item} />
      </div>
    </div>
  );
}
