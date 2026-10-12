import { renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useAttachmentSrc } from '@/hooks/use-attachment-src';

const attachment = vi.hoisted(() => ({ file: undefined as File | undefined }));
vi.mock('@assistant-ui/react', () => ({
  useAuiState: (selector: (state: unknown) => unknown) =>
    selector({
      attachment: { type: 'image', file: attachment.file },
    }),
}));

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('attachment object URL lifecycle', () => {
  it('releases removed files and makes a fresh URL when the same file is reattached', () => {
    const create = vi.fn().mockReturnValueOnce('blob:first').mockReturnValueOnce('blob:second');
    const revoke = vi.fn();
    vi.stubGlobal(
      'URL',
      Object.assign(class extends URL {}, {
        createObjectURL: create,
        revokeObjectURL: revoke,
      }),
    );
    const file = new File(['image'], 'image.png', { type: 'image/png' });
    attachment.file = file;
    const { result, rerender, unmount } = renderHook(() => useAttachmentSrc());
    expect(result.current).toBe('blob:first');
    attachment.file = undefined;
    rerender();
    expect(result.current).toBeUndefined();
    expect(revoke).toHaveBeenCalledWith('blob:first');
    attachment.file = file;
    rerender();
    expect(result.current).toBe('blob:second');
    unmount();
    expect(revoke).toHaveBeenCalledWith('blob:second');
  });
});
