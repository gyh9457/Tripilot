import { describe, expect, it, vi } from 'vitest';

const response = (status: number, body: unknown = {}) => ({
  ok: status < 400, status, headers: new Headers(), json: async () => body,
});
function sharedLocks() {
  let tail = Promise.resolve();
  return { request: <T,>(name: string, run: () => Promise<T>) => {
    expect(name).toBe('tripilot-auth-cookie-writer');
    const result = tail.then(run);
    tail = result.then(() => undefined, () => undefined);
    return result;
  } };
}

describe('same-origin independent page Cookie writers', () => {
  it.each([[200,'login'],[401,'login'],[200,'register'],[401,'register']] as const)
  ('serializes old refresh %s before new page %s', async (status, method) => {
    vi.stubGlobal('navigator', {locks:sharedLocks()});
    vi.resetModules(); const oldPage = (await import('@/lib/api')).api;
    vi.resetModules(); const newPage = (await import('@/lib/api')).api;
    let release!: () => void;
    let actor: string | null = 'old';
    const writes: string[] = [];
    const fetchMock = vi.fn((url: string) => {
      writes.push(url);
      if (url.endsWith('/auth/refresh')) return new Promise(resolve => {
        release = () => {actor = status === 200 ? 'old' : null; resolve(response(status,{id:'old'}));};
      });
      if (url.includes('/auth/')) { actor = 'new'; return Promise.resolve(response(200,{id:'new'})); }
      return Promise.resolve(response(200,{actor}));
    });
    vi.stubGlobal('fetch', fetchMock);
    const oldRefresh = oldPage.auth.me().catch(() => undefined);
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const newLogin = newPage.auth[method]({email:'new@example.com',password:'secret'});
    await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
    const beforeRelease = writes.length;
    release(); await Promise.all([oldRefresh,newLogin]);
    expect(beforeRelease).toBe(1);
    expect(actor).toBe('new');
    expect(await newPage.trips.get('owned')).toEqual({actor:'new'});
  });

  it('refuses Cookie writes when cross-page coordination is unavailable', async () => {
    vi.stubGlobal('navigator', {});
    const fetchMock = vi.fn().mockResolvedValue(response(200)); vi.stubGlobal('fetch',fetchMock);
    vi.resetModules(); const {api} = await import('@/lib/api');
    const error = await api.auth.login({email:'x',password:'x'}).catch(error => error);
    expect(error).toMatchObject({code:'auth_coordination_unavailable'});
    const {accessErrorMessage} = await import('@/lib/access-errors');
    expect(accessErrorMessage(error)).toContain('HTTPS');
    expect(accessErrorMessage(error)).toContain('Chrome');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('holds shared lock until the preceding response body is consumed', async () => {
    vi.stubGlobal('navigator', {locks:sharedLocks()});
    vi.resetModules(); const oldPage = (await import('@/lib/api')).api;
    vi.resetModules(); const newPage = (await import('@/lib/api')).api;
    let consume!: () => void;
    const fetchMock = vi.fn().mockResolvedValueOnce({...response(200),json:() => new Promise(r => {consume=()=>r({id:'old'});})})
      .mockResolvedValueOnce(response(200,{id:'new'}));
    vi.stubGlobal('fetch',fetchMock);
    const refresh = oldPage.auth.me();
    await vi.waitFor(() => expect(consume).toBeDefined());
    const login = newPage.auth.login({email:'new',password:'secret'});
    await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
    const beforeConsume = fetchMock.mock.calls.length;
    consume(); await Promise.all([refresh,login]);
    expect(beforeConsume).toBe(1);
  });
});
