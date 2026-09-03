import { AuthGuard } from '@/components/layout/auth-guard';
import { ConversationInput } from '@/components/trips/conversation-input';

export default function Home() {
  // 默认视图 = 新对话输入区;该路径不在 /trips 段下,需经 AuthGuard 跳转登录页
  return (
    <AuthGuard>
      <ConversationInput />
    </AuthGuard>
  );
}
