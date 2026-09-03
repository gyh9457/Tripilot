'use client';

import { useParams } from 'next/navigation';
import { AuthGuard } from '@/components/layout/auth-guard';
import { ConversationDetail } from '@/components/conversations/conversation-detail';

export default function ConversationPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <AuthGuard>
      <ConversationDetail id={id} />
    </AuthGuard>
  );
}
