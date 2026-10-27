import { test, expect, type Page, type APIRequestContext } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const api = `http://127.0.0.1:${process.env.E2E_API_PORT}/api/v1`;
const fake = `http://127.0.0.1:${process.env.E2E_FAKE_PORT}`;
const origin = process.env.FRONTEND_URL!;
const input = (page: Page) => page.getByRole('textbox', { name: 'Message input', exact: true });
const stop = (page: Page) => page.getByRole('button', { name: 'Stop generating', exact: true });
const initial = '想去厦门玩两天，两人同行，喜欢文化';
const silent = /正在停止|已停止|无法确认|停止失败|取消失败/;

test.beforeEach(async ({ context, request }) => {
  const allowed = new Set([origin, new URL(api).origin]);
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (allowed.has(url.origin)) return route.continue();
    if (url.origin === 'https://fonts.googleapis.com' && url.pathname === '/css2') {
      return route.fulfill({ status: 200, contentType: 'text/css', body: '/* local fonts */' });
    }
    fs.appendFileSync(path.join(process.env.E2E_RESULTS_DIR!, 'network-violations.jsonl'),
      JSON.stringify({ process: 'cancellation-browser', origin: url.origin }) + '\n');
    await route.abort('blockedbyclient');
  });
  await expect.poll(async () => {
    const snapshot = await (await request.get(fake + '/control/concurrency')).json();
    return Object.values(snapshot.counters as Record<string, { current: number }>).every(c => c.current === 0);
  }).toBe(true);
  expect((await request.post(fake + '/control/reset', { data: { scenario: 'success' } })).status()).toBe(200);
});

async function login(page: Page) {
  await page.goto('/login');
  await page.getByLabel('邮箱').fill('cancel@tripilot.example');
  await page.getByLabel('密码', { exact: true }).fill('E2e-password-2099!');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page).toHaveURL(origin + '/');
}

async function submit(page: Page, text: string) {
  await input(page).fill(text);
  await input(page).press('Enter');
}

async function block(request: APIRequestContext, operation: string) {
  expect((await request.post(fake + '/control/configure', {
    data: { operations: { [operation]: { block: true } } },
  })).status()).toBe(200);
}

async function waitCall(request: APIRequestContext, operation: string) {
  await expect.poll(async () => {
    const snapshot = await (await request.get(fake + '/control/concurrency')).json();
    return snapshot.counters[operation]?.current ?? 0;
  }).toBe(1);
}

async function waitDisconnect(request: APIRequestContext, operation: string) {
  await expect.poll(async () => {
    const snapshot = await (await request.get(fake + '/control/concurrency')).json();
    return snapshot.journal.some((e: { operation: string; outcome?: string }) =>
      e.operation === operation && e.outcome === 'disconnected');
  }).toBe(true);
}

async function assertSilent(page: Page) {
  await expect(page.getByText(silent)).toHaveCount(0);
  await expect(input(page)).toBeEnabled();
  await expect(page.getByTestId('generation-progress-card')).toHaveCount(0);
}

test('解析停止关闭真实模型连接，保留草稿，刷新不复活', async ({ page, request }) => {
  await block(request, 'llm.requirement_incomplete');
  await login(page);
  await submit(page, initial);
  await waitCall(request, 'llm.requirement_incomplete');
  await input(page).fill('尚未发送的草稿');
  const cancellation = page.waitForResponse(r => r.url().endsWith('/cancel') && r.request().method() === 'POST');
  await stop(page).click();
  expect([200, 202]).toContain((await cancellation).status());
  await assertSilent(page);
  await expect(input(page)).toHaveValue('尚未发送的草稿');
  await waitDisconnect(request, 'llm.requirement_incomplete');
  await page.reload();
  await assertSilent(page);
  await expect(stop(page)).toHaveCount(0);
  const snapshot = await (await request.get(fake + '/control/concurrency')).json();
  expect(snapshot.journal.filter((e: { event: string }) => e.event === 'start')).toHaveLength(1);
});

test('后台生成停止不追加提示，清理完成后可以续聊', async ({ page, request }) => {
  await block(request, 'llm.generation_tools');
  await login(page);
  for (const text of [initial, '2099-05-01 到 2099-05-02', '没问题，开始安排吧']) {
    const turn = page.waitForResponse(r => r.url().endsWith('/turns') && r.request().method() === 'POST');
    await submit(page, text);
    expect((await turn).ok()).toBe(true);
    if (text === initial) {
      await expect(page).toHaveURL(/\/conversations\/[0-9a-f-]+$/);
      await expect(page.getByText('打算什么时候出发、玩几天？', { exact: false })).toBeVisible();
    }
  }
  await waitCall(request, 'llm.generation_tools');
  await expect(page.getByTestId('planning-activity-block')).toBeVisible();
  await stop(page).click();
  await assertSilent(page);
  const next = page.waitForResponse(r => r.url().endsWith('/turns') && r.request().method() === 'POST');
  await submit(page, '2099-05-01 到 2099-05-02');
  await waitDisconnect(request, 'llm.generation_tools');
  expect((await next).ok()).toBe(true);
  await request.post(fake + '/control/release');
  await assertSilent(page);
});

test('停止丢失响应时静默恢复；停止前队列保留文本但不自动发送', async ({ page, context, request }) => {
  await block(request, 'llm.requirement_incomplete');
  await login(page);
  const turns: string[] = [];
  page.on('request', r => { if (r.url().endsWith('/turns')) turns.push(r.postData() ?? ''); });
  await submit(page, initial);
  await waitCall(request, 'llm.requirement_incomplete');
  await submit(page, '停止前排队的第二条');
  await expect(page.getByRole('textbox', { name: '待发送消息', exact: true })).toHaveCount(1);
  await submit(page, '停止前排队的第三条');
  await expect(page.getByRole('textbox', { name: '待发送消息', exact: true })).toHaveCount(2);
  await input(page).fill('正在编辑的草稿');
  // Deliver the real cancellation to the API, then lose only its response.
  let dropped = false;
  await page.route('**/operations/*/cancel', async route => {
    if (!dropped) {
      dropped = true;
      await route.fetch();
      await route.abort('connectionreset');
    } else await route.continue();
  });
  await stop(page).click();
  await assertSilent(page);
  await expect(input(page)).toHaveValue('正在编辑的草稿');
  const retained = page.getByRole('textbox', { name: '保留的消息', exact: true });
  await expect(retained).toHaveCount(2);
  await expect(retained.nth(0)).toHaveValue('停止前排队的第二条');
  await expect(retained.nth(1)).toHaveValue('停止前排队的第三条');
  await waitDisconnect(request, 'llm.requirement_incomplete');
  expect(turns).toHaveLength(1);
  await page.reload();
  await assertSilent(page);
  await expect(retained).toHaveCount(2);
  const other = await context.newPage();
  await other.goto(page.url());
  await assertSilent(other);
  await expect(other.getByRole('textbox', { name: '待发送消息', exact: true })).toHaveCount(0);
  expect(turns).toHaveLength(1);
  const snapshot = await (await request.get(fake + '/control/concurrency')).json();
  expect(snapshot.journal.filter((e: { event: string }) => e.event === 'start')).toHaveLength(1);
  await other.close();
});

test('切页断开订阅不隐式取消后台任务', async ({ page, context, request }) => {
  await block(request, 'llm.generation_tools');
  await login(page);
  let operation = '';
  for (const text of [initial, '2099-05-01 到 2099-05-02', '没问题，开始安排吧']) {
    const turn = page.waitForResponse(r => r.url().endsWith('/turns') && r.request().method() === 'POST');
    await submit(page, text);
    const response = await turn;
    expect(response.ok()).toBe(true);
    operation = response.request().postDataJSON().message_id;
    if (text === initial) {
      await expect(page).toHaveURL(/\/conversations\/[0-9a-f-]+$/);
      await expect(page.getByText('打算什么时候出发、玩几天？', { exact: false })).toBeVisible();
    }
  }
  await waitCall(request, 'llm.generation_tools');
  let cancels = 0;
  context.on('request', r => { if (r.url().endsWith('/cancel')) cancels++; });
  await page.goto('/');
  const status = await context.request.get(`${api}/operations/${operation}`);
  expect(status.status()).toBe(200);
  expect((await status.json()).state).toBe('running');
  expect(cancels).toBe(0);
  // Cleanup is explicit test-owner cancellation, after the assertion.
  expect([200, 202]).toContain((await context.request.post(`${api}/operations/${operation}/cancel`, {
    headers: { Origin: origin },
  })).status());
  await waitDisconnect(request, 'llm.generation_tools');
});

test('另一标签页恢复活动解析时，待发送消息须等前一轮完成且只接纳一次', async ({ page, context, request }) => {
  await block(request, 'llm.requirement_incomplete');
  await login(page);
  const created = await context.request.post(`${api}/conversations`, {
    headers: { Origin: origin }, data: {},
  });
  expect(created.status()).toBe(201);
  const conversationURL = `${origin}/conversations/${(await created.json()).id}`;
  await page.goto(conversationURL);
  await expect(input(page)).toBeEnabled();
  const turnRequests: { text: string; message_id: string }[] = [];
  context.on('request', req => {
    if (req.url().endsWith('/turns') && req.method() === 'POST') {
      turnRequests.push(req.postDataJSON());
    }
  });
  await submit(page, initial);
  await waitCall(request, 'llm.requirement_incomplete');
  const other = await context.newPage();
  await other.goto(conversationURL);
  await expect(input(other)).toBeEnabled();
  await expect(stop(other)).toBeVisible();
  await submit(other, '2099-05-01 到 2099-05-02');
  await expect(other.getByRole('textbox', { name: '待发送消息', exact: true })).toHaveCount(1);
  await expect(page.getByRole('textbox', { name: '待发送消息', exact: true })).toHaveCount(1);
  expect(turnRequests).toHaveLength(1);
  const first = await context.request.get(`${api}/operations/${turnRequests[0].message_id}`);
  expect(first.status()).toBe(200);
  expect(['reserved', 'running']).toContain((await first.json()).state);
  const held = await (await request.get(fake + '/control/concurrency')).json();
  expect(held.journal.filter((event: { event: string }) => event.event === 'start')).toHaveLength(1);
  // Refresh the queue-owning tab while the original API request still executes.
  // Both restored composers now observe the same pending message and active ID.
  await other.reload();
  await expect(other.getByRole('textbox', { name: '待发送消息', exact: true })).toHaveCount(1);
  await expect(stop(other)).toBeVisible();
  expect(turnRequests).toHaveLength(1);
  const dates = context.waitForEvent('response', {
    predicate: response => response.url().endsWith('/turns')
      && response.request().postDataJSON()?.text === '2099-05-01 到 2099-05-02',
  });
  await request.post(fake + '/control/release');
  expect((await dates).ok()).toBe(true);
  await expect(page.getByRole('textbox', { name: '待发送消息', exact: true })).toHaveCount(0);
  await expect(other.getByRole('textbox', { name: '待发送消息', exact: true })).toHaveCount(0);
  expect(turnRequests).toHaveLength(2);
  expect(new Set(turnRequests.map(turn => turn.message_id)).size).toBe(2);
  const completed = await context.request.get(`${api}/operations/${turnRequests[1].message_id}`);
  expect((await completed.json()).state).toBe('succeeded');
  await other.close();
});
