import { AuthGuard } from '@/components/layout/auth-guard';
import { KnowledgeEvals } from '@/components/internal/knowledge-evals';

export default function KnowledgeEvalsPage() {
  return (
    <AuthGuard>
      <KnowledgeEvals />
    </AuthGuard>
  );
}
