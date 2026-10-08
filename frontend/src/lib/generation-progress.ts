import type { TripProgressEvent } from '@/lib/api';

export function acceptProgress(
  current: TripProgressEvent | null,
  incoming: TripProgressEvent,
): TripProgressEvent {
  if (!current || current.trip_id !== incoming.trip_id) return incoming;
  if (incoming.run_id < current.run_id) return current;
  if (incoming.run_id === current.run_id && incoming.seq <= current.seq) return current;
  return incoming;
}
