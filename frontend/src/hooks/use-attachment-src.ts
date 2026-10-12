'use client';

import { useMemo, useSyncExternalStore } from 'react';
import { useAuiState } from '@assistant-ui/react';
import { useShallow } from 'zustand/react/shallow';

const createFileSource = (file: File | undefined) => {
  let url: string | undefined;
  return {
    getSnapshot: () => url,
    subscribe: (notify: () => void) => {
      if (!file) return () => {};
      const objectUrl = URL.createObjectURL(file);
      url = objectUrl;
      notify();
      return () => {
        url = undefined;
        URL.revokeObjectURL(objectUrl);
      };
    },
  };
};

const useFileSrc = (file: File | undefined) => {
  const source = useMemo(() => createFileSource(file), [file]);
  return useSyncExternalStore(source.subscribe, source.getSnapshot, () => undefined);
};

export const useAttachmentSrc = () => {
  const { file, src } = useAuiState(
    useShallow((s): { file?: File; src?: string } => {
      if (s.attachment.type !== 'image') return {};
      if (s.attachment.file) return { file: s.attachment.file };
      const src = s.attachment.content?.filter((c) => c.type === 'image')[0]?.image;
      if (!src) return {};
      return { src };
    }),
  );

  return useFileSrc(file) ?? src;
};
