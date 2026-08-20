// frontend/src/app/trips/layout.tsx
import { AuthGuard } from '@/components/layout/auth-guard';
import { Header } from '@/components/layout/header';

export default function TripsLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthGuard>
      <Header />
      <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
    </AuthGuard>
  );
}
