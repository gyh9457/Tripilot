'use client';

import { useCallback, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';

export function useNewConversation(onNavigate?: () => void) {
  const router = useRouter();
  const pathname = usePathname();
  const [messageState, setMessageState] = useState<{ id: string | null; has: boolean | null }>({ id: null, has: null });
  const [switchingFromPath, setSwitchingFromPath] = useState<string | null>(null);
  if (switchingFromPath !== null && pathname !== switchingFromPath) setSwitchingFromPath(null);

  const switching = switchingFromPath === pathname;
  const currentId = pathname.startsWith('/conversations/') ? pathname.split('/')[2] : null;
  const newDisabled = switching || pathname === '/' || (currentId !== null && (messageState.id !== currentId || messageState.has !== true));
  const onCurrentMessageStateChange = useCallback((id: string | null, has: boolean | null) => {
    setMessageState({ id, has });
  }, []);

  const handleNewConversation = () => {
    if (newDisabled) return;
    setSwitchingFromPath(pathname);
    router.push('/');
    onNavigate?.();
  };

  return { newDisabled, onCurrentMessageStateChange, handleNewConversation };
}
