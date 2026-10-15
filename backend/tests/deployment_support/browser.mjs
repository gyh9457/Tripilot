import { chromium, expect as playwrightExpect, request } from '@playwright/test';
import fs from 'node:fs';
import assert from 'node:assert/strict';

const origin = 'https://tripilot.test';
const fixture = 'https://llm.tripilot.test';
const state = '/state';
const results = '/results';
const phase = process.argv[2] || 'flow';
const expect = playwrightExpect.configure({ timeout: 15_000 });
const browser = await chromium.launch({ args: ['--no-sandbox', '--disable-background-networking', '--disable-quic'] });
// Chromium trusts the explicit per-run CA imported into NSS by the container command.
const context = await browser.newContext({ serviceWorkers: 'block', locale: 'zh-CN',
  ...(phase === 'persist' ? { storageState: state + '/session.json' } : {}) });
const denied = [];
await context.route('**/*', async route => {
  const url = new URL(route.request().url());
  if (url.origin === origin) {
    assert(!url.pathname.startsWith('/api/') || url.pathname.startsWith('/api/v1/'));
    await route.continue();
  } else if (url.origin === 'https://fonts.googleapis.com' && url.pathname === '/css2'
    && route.request().resourceType() === 'stylesheet') {
    await route.fulfill({ status: 200, contentType: 'text/css', body: '/* deterministic local fallback fonts */' });
  } else {
    denied.push({ process: 'browser', reason: 'unapproved browser origin' });
    fs.appendFileSync(results + '/network-violations.jsonl', JSON.stringify(denied.at(-1)) + '\n');
    await route.abort('blockedbyclient');
  }
});
await context.addInitScript(() => {
  const Original = window.EventSource;
  window.__streams = [];
  window.EventSource = class extends Original {
    constructor(...args) {
      super(...args);
      const record = { url: args[0], opened: Date.now(), statuses: [], progress: [], errors: 0 };
      window.__streams.push(record);
      this.addEventListener('status', e => record.statuses.push(JSON.parse(e.data)));
      this.addEventListener('progress', e => record.progress.push(JSON.parse(e.data)));
      this.addEventListener('error', () => record.errors++);
    }
  };
});
const page = await context.newPage();
page.on('request', value => fs.appendFileSync(results + '/browser-requests.jsonl', JSON.stringify({
  method: value.method(), path: new URL(value.url()).pathname,
}) + '\n'));
page.on('response', value => fs.appendFileSync(results + '/browser-responses.jsonl', JSON.stringify({
  status: value.status(), path: new URL(value.url()).pathname,
}) + '\n'));
const control = await request.newContext({ baseURL: fixture });
const headers = { Origin: origin };
async function records() {
  const response = await control.get('/control/records');
  assert.equal(response.status(), 200);
  const value = await response.json();
  assert.deepEqual(value.violations, []);
  return value;
}
async function login(email) {
  await page.goto(origin + '/login');
  await page.getByLabel('邮箱').fill(email);
  await page.getByLabel('密码', { exact: true }).fill('E2e-password-2099!');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page).toHaveURL(origin + '/');
}
async function send(text) {
  const input = page.getByRole('textbox', { name: 'Message input' });
  await expect(input).toBeEnabled();
  await input.fill(text);
  const [actual] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith('/turns') && r.request().method() === 'POST'),
    page.getByRole('button', { name: '发送', exact: true }).click(),
  ]);
  assert.equal(actual.status(), 200);
  return await actual.json();
}
try {
  if (phase === 'persist') {
    const saved = JSON.parse(fs.readFileSync(state + '/flow.json'));
    const before = await records();
    assert.equal((await context.request.post(origin + '/api/v1/auth/refresh', { headers })).status(), 200);
    const retainedUsage = await (await context.request.get(origin + '/api/v1/usage/me')).json();
    if (retainedUsage.reset_at === saved.usage.reset_at) {
      assert.deepEqual(retainedUsage, saved.usage);
    } else {
      assert(Date.parse(retainedUsage.reset_at) > Date.parse(saved.usage.reset_at));
      assert.equal(retainedUsage.used, 0);
      assert.equal(retainedUsage.limit, 1000);
      assert.equal(retainedUsage.remaining, 1000);
    }
    await page.goto(origin + '/conversations/' + saved.conversation);
    await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
    await expect(page.getByTestId('conversation-header')).toContainText('已生成');
    assert.deepEqual((await records()).calls, before.calls);
    assert.equal((await context.request.post(origin + '/api/v1/auth/logout', { headers })).status(), 200);
    assert.equal((await context.request.get(origin + '/api/v1/usage/me')).status(), 401);
    fs.writeFileSync(results + '/persistence-browser.json', JSON.stringify({ sessionRetained: true, tripRetained: true, quotaRetained: true, noRegeneration: true }));
  } else {
    assert.equal((await context.request.get(origin + '/api/v1/usage/me')).status(), 401);
    await page.goto(origin + '/login');
    await expect(page.getByRole('link', { name: /注册|忘记密码/ })).toHaveCount(0);
    assert.equal((await context.request.post(origin + '/api/v1/auth/register', { headers,
      data: { email: 'closed@tripilot.example', password: 'E2e-password-2099!' } })).status(), 403);
    assert.equal((await control.post('/control/reset', { data: { scenario: 'success' } })).status(), 200);
    await login('success@tripilot.example');
    const cookies = await context.cookies(origin + '/api/v1/auth/refresh');
    for (const name of ['access_token', 'refresh_token']) {
      const cookie = cookies.find(c => c.name === name);
      assert(cookie && cookie.secure && cookie.httpOnly && cookie.sameSite === 'Lax');
    }
    assert.equal((await context.request.post(origin + '/api/v1/trips/parse', {
      headers: { Origin: 'https://untrusted.example' }, data: { text: '厦门两日游' } })).status(), 403);
    assert.equal((await records()).calls.length, 0);
    const initialDetail = page.waitForResponse(r => /\/api\/v1\/conversations\/[0-9a-f-]+$/.test(r.url()) && r.request().method() === 'GET');
    await send('想去厦门玩两天，两人同行，喜欢文化');
    await initialDetail;
    await expect(page).toHaveURL(/\/conversations\/[0-9a-f-]+$/);
    await expect(page.getByTestId('conversation-header')).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Message input' })).toHaveValue('');
    await expect(page.getByText('打算什么时候出发、玩几天？', { exact: false })).toBeVisible();
    await send('2099-05-01 到 2099-05-02');
    await expect(page.getByText('帮你确认一下：', { exact: false })).toBeVisible();
    const confirmed = await send('没问题，开始安排吧');
    const trip = confirmed.trip.id;
    const conversation = new URL(page.url()).pathname.split('/')[2];
    await expect(page.getByTestId('generation-progress-card')).toBeVisible();
    await expect.poll(async () => (await records()).calls.filter(c => c.stage === 'generation_tools').length).toBe(1);
    await expect.poll(() => page.evaluate(() => window.__streams.some(s => s.statuses.length && s.progress.length))).toBe(true);
    // A second tab shares the authenticated user while the original Worker is
    // held. The server must refuse new activity and preserve the typed intent.
    const secondTab = await context.newPage();
    await secondTab.goto(origin + '/');
    const concurrentText = '我想去厦门玩两天';
    const competing = secondTab.waitForResponse(r => r.url().endsWith('/turns') && r.request().method() === 'POST');
    await secondTab.getByRole('textbox', { name: 'Message input' }).fill(concurrentText);
    await secondTab.getByRole('button', { name: '发送', exact: true }).click();
    const capacityResponse = await competing;
    assert.equal(capacityResponse.status(), 429);
    assert.equal((await capacityResponse.json()).error, 'user_concurrency_exceeded');
    await expect(secondTab.getByTestId('access-error')).toHaveText('你已有其他操作正在处理中，请等待完成后手动重试。');
    const callsBeforeManualRetry = (await records()).calls;
    const [manualRetry] = await Promise.all([
      secondTab.waitForResponse(r => r.url().endsWith('/turns') && r.request().method() === 'POST'),
      secondTab.getByRole('button', { name: '重试发送', exact: true }).click(),
    ]);
    assert.equal(manualRetry.status(), 429);
    assert.equal(manualRetry.request().postDataJSON().text, concurrentText);
    assert.notEqual(manualRetry.request().postDataJSON().message_id, capacityResponse.request().postDataJSON().message_id);
    assert.deepEqual((await records()).calls, callsBeforeManualRetry);
    fs.writeFileSync(results + '/capacity-browser.json', JSON.stringify({ userConcurrentStatus: 429, preservedText: true, freshManualIntent: true, noExternalCalls: true }));
    await secondTab.close();
    // Deliberately hold the real Worker request for >30s; initial frames must already have arrived.
    await page.waitForTimeout(35_000);
    const idle = await page.evaluate(() => window.__streams.at(-1));
    assert.equal(idle.errors, 0);
    assert(idle.statuses.length > 0 && idle.progress.length > 0);
    const beforeReconnect = (await records()).calls;
    for (let index = 0; index < 3; index++) {
      await page.goto(origin + '/');
      fs.writeFileSync(`${state}/disconnect-${index}.json`, JSON.stringify({ trip }));
      await expect.poll(() => fs.existsSync(`${state}/disconnect-${index}.verified`), { timeout: 20_000 }).toBe(true);
      await page.goto(origin + '/conversations/' + conversation);
      await expect(page.getByTestId('generation-progress-card')).toBeVisible();
      await expect.poll(() => page.evaluate(() => window.__streams.some(s => s.statuses.length && s.progress.length))).toBe(true);
      assert.deepEqual((await records()).calls, beforeReconnect);
    }
    assert.equal((await control.post('/control/release')).status(), 200);
    await expect(page.getByTestId('conversation-header')).toContainText('已生成');
    await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
    await expect(page.getByText('鼓浪屿', { exact: false })).toBeVisible();
    await expect(page.getByText('南普陀寺', { exact: false })).toBeVisible();
    const successRecords = await records();
    assert(successRecords.calls.some(c => c.kind === 'mcp' && c.method === 'tools/call'));
    assert(successRecords.calls.some(c => c.stage === 'generation_plan'));
    await page.reload();
    await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
    assert.deepEqual((await records()).calls, successRecords.calls);
    const usage = await (await context.request.get(origin + '/api/v1/usage/me')).json();
    assert.equal(usage.used, successRecords.calls.filter(c => c.kind === 'llm').length);
    await context.storageState({ path: state + '/session.json' });
    fs.writeFileSync(state + '/flow.json', JSON.stringify({ conversation, trip, usage }));
    fs.writeFileSync(results + '/success-browser.json', JSON.stringify({ conversation, trip, usage, records: successRecords, idleSeconds: 35, disconnects: 3, secureCookies: true }));
    // A second real account exercises Worker failure; no business API is intercepted.
    await context.clearCookies();
    assert.equal((await control.post('/control/reset', { data: { scenario: 'failure' } })).status(), 200);
    await login('failure@tripilot.example');
    const failureDetail = page.waitForResponse(r => /\/api\/v1\/conversations\/[0-9a-f-]+$/.test(r.url()) && r.request().method() === 'GET');
    await send('想去厦门玩两天，两人同行，喜欢文化');
    await failureDetail;
    await expect(page).toHaveURL(/\/conversations\/[0-9a-f-]+$/);
    await expect(page.getByTestId('conversation-header')).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Message input' })).toHaveValue('');
    await send('2099-05-01 到 2099-05-02');
    await send('没问题，开始安排吧');
    const failureConversation = new URL(page.url()).pathname.split('/')[2];
    assert.equal((await control.post('/control/release')).status(), 200);
    await expect(page.getByTestId('conversation-header')).toContainText('生成失败');
    // A unique rejected login reveals the actual rate-limit identity without a public debug API.
    assert.equal((await context.request.post(origin + '/api/v1/auth/login', {
      headers: { ...headers, 'X-Forwarded-For': '203.0.113.99', Forwarded: 'for=203.0.113.99;proto=http',
        'X-Real-IP': '203.0.113.99', 'X-Forwarded-Proto': 'http' },
      data: { email: 'proxy-proof@tripilot.example', password: 'E2e-password-2099!' },
    })).status(), 401);
    await page.reload();
    await expect(page.getByTestId('conversation-header')).toContainText('生成失败');
    fs.writeFileSync(results + '/failure-browser.json', JSON.stringify({ conversation: failureConversation, records: await records() }));
  }
  assert.deepEqual(denied, []);
} catch (error) {
  await page.screenshot({ path: results + '/browser-' + phase + '-failure.png', fullPage: true });
  fs.writeFileSync(results + '/browser-' + phase + '-failure.txt', await page.locator('body').innerText());
  throw error;
} finally {
  await control.dispose();
  await context.close();
  await browser.close();
}
