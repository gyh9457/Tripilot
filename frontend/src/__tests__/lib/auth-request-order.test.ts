import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '@/lib/api';

const fetchMock = vi.fn();
const response = (status: number, body: unknown = {}) => ({
  ok: status < 400, status, json: async () => body, headers: new Headers(),
});
beforeEach(() => { fetchMock.mockReset(); vi.stubGlobal('fetch', fetchMock); });

describe('auth Cookie writer ordering', () => {
  it.each([
    [401, 'login'], [200, 'login'], [401, 'register'], [200, 'register'],
  ] as const)('settles pending refresh %s before sending %s', async (status, method) => {
    let release!: () => void;
    let cookieIdentity: string | null = 'old-account';
    const paths: string[] = [];
    fetchMock.mockImplementation((url: string) => {
      paths.push(url);
      if (url.endsWith('/auth/refresh')) return new Promise(resolve => {
        release = () => {
          // Browser applies Set-Cookie headers before resolving fetch.
          cookieIdentity = status === 401 ? null : 'old-account';
          resolve(response(status, {id:'old-account'}));
        };
      });
      cookieIdentity = 'new-account';
      return Promise.resolve(response(200, {id:'new-account'}));
    });
    const initial = api.auth.me().catch(() => undefined);
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const replacement = api.auth[method]({email:'new@example.com',password:'secret'});
    await Promise.resolve(); await Promise.resolve();
    const startedBeforeRefresh = paths.length;
    release();
    await Promise.all([initial, replacement]);
    expect(startedBeforeRefresh).toBe(1);
    expect(paths[0]).toMatch(/\/auth\/refresh$/);
    expect(paths[1]).toMatch(new RegExp(`/auth/${method}$`));
    expect(cookieIdentity).toBe('new-account');
  });

  it('continues the Cookie writer queue after a network rejection', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('network failed'))
      .mockResolvedValueOnce(response(200,{id:'new'}))
      .mockResolvedValueOnce(response(204));
    const refresh = api.auth.me().catch(() => undefined);
    const login = api.auth.login({email:'new@example.com',password:'secret'});
    const logout = api.auth.logout();
    await Promise.all([refresh, login, logout]);
    expect(fetchMock.mock.calls.map(([url]) => String(url).split('/auth/')[1]))
      .toEqual(['refresh','login','logout']);
  });
});
