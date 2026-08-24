import Link from 'next/link';
import { Trip } from '@/types';
import { TripCard } from '@/components/trips/trip-card';
import { Button } from '@/components/ui/button';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'https://localhost:8000/api/v1';

async function getTrips(): Promise<Trip[]> {
  try {
    const res = await fetch(`${API_BASE}/trips`, {
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      cache: 'no-store',
    });
    if (!res.ok) return [];
    return res.json();
  } catch {
    return [];
  }
}

export default async function TripsPage() {
  const trips = await getTrips();

  return (
    <div>
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-bold">我的行程</h1>
        <Link href="/trips/new">
          <Button>+ 创建行程</Button>
        </Link>
      </div>

      {trips.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-lg border border-dashed py-16">
          <p className="text-muted-foreground">还没有行程</p>
          <Link href="/trips/new" className="mt-2">
            <Button variant="outline">创建第一个行程</Button>
          </Link>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {trips.map((trip) => (
            <TripCard key={trip.id} trip={trip} />
          ))}
        </div>
      )}
    </div>
  );
}
