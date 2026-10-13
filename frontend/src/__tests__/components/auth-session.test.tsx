import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import { AuthProvider, useAuth } from '@/lib/auth-context';
import { AuthGuard } from '@/components/layout/auth-guard';
import { api, beginAuthSession } from '@/lib/api';
const { replace } = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace }) }));
const user = { id: 'u', email: 'x@x.com', display_name: 'New user' };
const response = (status: number, body: unknown = {}) => ({
  ok: status < 400,
  status,
  json: async () => body,
  headers: new Headers(),
});
const fetchMock = vi.fn();
function Consumer() {
  const { user, login } = useAuth();
  return (
    <>
      <p>{user?.display_name || 'public'}</p>
      <button onClick={() => void login('x', 'y')}>sign in</button>
    </>
  );
}
beforeEach(() => {
  beginAuthSession();
  fetchMock.mockReset();
  replace.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});
describe('auth lifecycle', () => {
  it('waits for public refresh rejection before establishing a new login', async () => {
    let resolve!: (v: unknown) => void;
    fetchMock
      .mockReturnValueOnce(
        new Promise((r) => {
          resolve = r;
        }),
      )
      .mockResolvedValueOnce(response(200, user));
    render(
      <AuthProvider>
        <Consumer />
      </AuthProvider>,
    );
    await act(async () => {
      screen.getByRole('button', { name: 'sign in' }).click();
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(screen.getByText('public')).toBeInTheDocument();
    await act(async () => resolve(response(401)));
    expect(screen.getByText('New user')).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });
  it('keeps public initialization failure on the public page', async () => {
    fetchMock.mockResolvedValue(response(401));
    render(
      <AuthProvider>
        <Consumer />
      </AuthProvider>,
    );
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(replace).not.toHaveBeenCalled();
  });
  it('removes protected content and replaces login only once on concurrent 401', async () => {
    fetchMock.mockResolvedValueOnce(response(200, user));
    render(
      <AuthProvider>
        <AuthGuard>
          <p>private cache</p>
        </AuthGuard>
      </AuthProvider>,
    );
    expect(await screen.findByText('private cache')).toBeInTheDocument();
    fetchMock.mockResolvedValue(response(401));
    await act(async () => {
      await Promise.allSettled([api.conversations.list(), api.trips.get('x')]);
    });
    expect(screen.queryByText('private cache')).not.toBeInTheDocument();
    expect(replace).toHaveBeenCalledExactlyOnceWith('/login');
  });
  it('redirects a protected initialization refresh failure', async () => {
    fetchMock.mockResolvedValue(response(401));
    render(
      <AuthProvider>
        <AuthGuard>private</AuthGuard>
      </AuthProvider>,
    );
    await waitFor(() => expect(replace).toHaveBeenCalledExactlyOnceWith('/login'));
  });
});
