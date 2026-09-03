// frontend/src/components/layout/conversation-sidebar.tsx
'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useConversations } from '@/lib/conversations-context';

export function ConversationSidebar() {
  const pathname = usePathname();
  const { conversations, isLoading } = useConversations();

  return (
    <aside className="flex h-full w-64 shrink-0 flex-col border-r bg-muted/30">
      <div className="flex flex-col gap-1 p-3">
        <Link
          href="/"
          className="rounded-md px-3 py-2 text-sm font-medium transition-colors hover:bg-accent"
        >
          + 新会话
        </Link>
        <Link
          href="/trips"
          className="rounded-md px-3 py-2 text-sm font-medium transition-colors hover:bg-accent"
        >
          我的行程
        </Link>
      </div>

      <div className="flex-1 overflow-y-auto px-2 pb-4">
        {isLoading ? (
          <ul className="space-y-1">
            {[0, 1, 2].map((i) => (
              <li key={i} className="h-9 animate-pulse rounded-md bg-muted" />
            ))}
          </ul>
        ) : conversations.length === 0 ? (
          <p className="px-3 py-2 text-sm text-muted-foreground">还没有会话</p>
        ) : (
          <ul className="space-y-1">
            {conversations.map((c) => {
              const active = pathname === `/conversations/${c.id}`;
              return (
                <li key={c.id}>
                  <Link
                    href={`/conversations/${c.id}`}
                    className={`block truncate rounded-md px-3 py-2 text-sm transition-colors hover:bg-accent ${
                      active ? 'bg-accent font-medium' : ''
                    }`}
                  >
                    {c.title}
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </aside>
  );
}
