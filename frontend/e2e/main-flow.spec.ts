import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const fakeURL = `http://127.0.0.1:${process.env.E2E_FAKE_PORT}`;
const apiURL = `http://127.0.0.1:${process.env.E2E_API_PORT}`;
const frontendURL = process.env.FRONTEND_URL!;
const results = process.env.E2E_RESULTS_DIR!;
const root = path.resolve(process.cwd(), '..');

interface CallRecord {
  kind: string;
  stage?: string;
  method?: string;
  name?: string;
}

interface Records {
  calls: CallRecord[];
  violations: string[];
}

test.beforeEach(async ({ context }) => {
  const allowed = new Set([new URL(frontendURL).origin, new URL(apiURL).origin]);
  await context.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    if (allowed.has(url.origin)) {
      await route.continue();
    } else if (url.origin === 'https://fonts.googleapis.com' && url.pathname === '/css2'
      && route.request().resourceType() === 'stylesheet') {
      // Fixed asset fixture: typography is outside the business-flow assertions.
      await route.fulfill({ status: 200, contentType: 'text/css', body: '/* use local fallback fonts */' });
    } else {
      // Persist evidence even if the application catches the network error.
      fs.appendFileSync(path.join(results, 'network-violations.jsonl'), JSON.stringify({
        process: 'browser', reason: 'origin not allowed', origin: url.origin,
      }) + '\n');
      await route.abort('blockedbyclient');
    }
  });
});

async function send(page: Page, text: string) {
  const input = page.getByRole('textbox', { name: 'Message input' });
  await expect(input).toBeEnabled();
  await input.fill(text);
  const turn = page.waitForResponse((response) =>
    response.url().includes('/turns') && response.request().method() === 'POST', { timeout: 30_000 });
  await page.getByRole('button', { name: /^(发送|开始规划)$/ }).click();
  expect((await turn).ok()).toBeTruthy();
}

async function confirmPlanning(page: Page, email: string, onGenerationStart?: () => void) {
  await page.goto('/');
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel('邮箱').fill(email);
  await page.getByLabel('密码', { exact: true }).fill('E2e-password-2099!');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page).toHaveURL(frontendURL + '/');
  await send(page, '想去厦门玩两天，两人同行，喜欢文化');
  await expect(page).toHaveURL(/\/conversations\/[0-9a-f-]+$/);
  await expect(page.getByText('打算什么时候出发、玩几天？', { exact: false })).toBeVisible();
  await send(page, '2099-05-01 到 2099-05-02');
  await expect(page.getByText('帮你确认一下：', { exact: false })).toBeVisible();
  onGenerationStart?.();
  await send(page, '没问题，开始安排吧');
  await expect(page.getByTestId('planning-activity-block')).toBeVisible();
  await expect(page.getByTestId('planning-activity-block')).toContainText('正在生成行程');
  await expect.poll(() => page.getByTestId('planning-activity-block').evaluate(element => Boolean(element.closest('[data-role="assistant"]')))).toBe(true);
  return new URL(page.url()).pathname.split('/')[2];
}

function inspectDatabase(email: string, id: string, status: 'generated' | 'failed') {
  const output = execFileSync(path.join(root, 'backend/.venv/bin/python'), [
    '-m', 'tests.browser_support.data', 'check', '--email', email,
    '--conversation-id', id, '--status', status,
  ], { cwd: path.join(root, 'backend'), env: process.env, encoding: 'utf8', timeout: 15_000 });
  return JSON.parse(output.trim().split('\n').at(-1)!);
}

test('手机浏览器规划、恢复、查看行程与续聊', { tag: '@mobile' }, async ({ page, context, request }, testInfo) => {
  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } })).ok()).toBeTruthy();
  let turnRequests = 0;
  page.on('request', (outgoing) => {
    if (outgoing.method() === 'POST' && outgoing.url().endsWith('/turns')) turnRequests += 1;
  });
  // One account per browser project preserves the production-like per-user request limit.
  const id = await confirmPlanning(page, `${testInfo.project.name}@tripilot.example`);
  const input = page.getByRole('textbox', { name: 'Message input' });
  const viewport = page.viewportSize()!;
  await page.setViewportSize({ ...viewport, height: 420 });
  await expect(input).toBeInViewport();
  await expect(page.getByRole('button', { name: '停止', exact: true })).toBeInViewport();
  const queueSend = page.getByRole('button', { name: '排队发送' });
  await expect(queueSend).toBeInViewport();
  await page.setViewportSize(viewport);
  await page.getByRole('button', { name: '查看当前进度' }).tap();
  await expect(page.getByTestId('planning-activity-block').getByRole('button', { name: /收起过程/ })).toHaveAttribute('aria-expanded', 'true');
  await input.fill('第二天想晚点出门');
  await input.press('Enter');
  await expect(input).toHaveValue('第二天想晚点出门\n');
  await queueSend.tap();
  const queue = page.getByRole('button', { name: '待发送 1 条' });
  await expect(queue).toBeVisible();
  await expect(input).toBeEmpty();
  await expect(page.getByRole('textbox', { name: '待发送消息' })).toBeHidden();
  await queue.tap();
  await expect(page.getByRole('textbox', { name: '待发送消息' })).toHaveValue('第二天想晚点出门');
  await page.getByRole('button', { name: '撤回' }).tap();
  await page.getByRole('button', { name: '已保留 1 条' }).tap();
  const navigation = page.getByRole('button', { name: '打开会话菜单' });
  await expect(navigation).toBeVisible();
  await navigation.tap();
  const menu = page.getByRole('dialog', { name: '会话菜单' });
  await expect(menu.getByRole('heading', { name: '历史会话' })).toBeVisible();
  await expect(menu.getByRole('button', { name: '设置' })).toBeVisible();
  const current = menu.locator(`a[href="/conversations/${id}"]`);
  await expect(current).toBeVisible();
  await menu.getByRole('button', { name: '会话操作' }).first().tap();
  await expect(page.getByRole('menuitem', { name: '重命名' })).toBeVisible();
  await expect(page.getByRole('menuitem', { name: '删除' })).toBeVisible();
  await page.keyboard.press('Escape');
  await current.tap();
  await expect(menu).toBeHidden();
  await navigation.tap();
  await menu.getByRole('button', { name: '关闭会话菜单' }).tap();
  await expect(menu).toBeHidden();
  await expect(page).toHaveURL(frontendURL + `/conversations/${id}`);
  await navigation.tap();
  await expect(menu).toBeVisible();
  await page.touchscreen.tap(viewport.width - 12, Math.floor(viewport.height / 2));
  await expect(menu).toBeHidden();

  const runsURL = apiURL + `/api/v1/conversations/${id}/planning-runs`;
  const beforeDisconnect = await (await context.request.get(runsURL)).json();
  expect(beforeDisconnect.items).toHaveLength(1);
  const operationId = beforeDisconnect.items[0].operation_id;
  await context.setOffline(true);
  expect((await request.post(fakeURL + '/control/release')).ok()).toBeTruthy();
  await expect.poll(async () => {
    const response = await context.request.get(apiURL + `/api/v1/operations/${operationId}`);
    return (await response.json()).state;
  }).toBe('succeeded');
  await context.setOffline(false);
  const summary = page.getByRole('region', { name: '行程摘要' });
  await expect(summary).toContainText('共 2 天');
  await expect(page.getByTestId('plan-day-section').first()).toBeHidden();
  const recovered = await (await context.request.get(runsURL)).json();
  expect(recovered.items.map((run: { operation_id: string }) => run.operation_id)).toEqual([operationId]);
  expect(turnRequests).toBe(3);

  await input.fill('保留第一天和酒店，');
  await input.press('Enter');
  await expect(input).toHaveValue('保留第一天和酒店，\n');
  await input.fill('保留第一天和酒店，只把第二天下午改成室内活动');
  await page.getByRole('link', { name: '查看行程' }).tap();
  await expect(page).toHaveURL(/\?readonly=1$/);
  await expect(navigation).toBeHidden();
  await expect(page.getByRole('heading', { name: /^第 1 天/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /^第 2 天/ })).toBeVisible();
  const itineraryItem = page.getByRole('heading', { name: '海边散步', exact: true });
  await itineraryItem.scrollIntoViewIfNeeded();
  await expect(itineraryItem).toBeInViewport();
  await expect(page.getByRole('link', { name: '返回会话' })).toBeInViewport();
  await page.getByRole('link', { name: '返回会话' }).tap();
  await expect(input).toHaveValue('保留第一天和酒店，只把第二天下午改成室内活动');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);

  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } })).ok()).toBeTruthy();
  await page.getByRole('button', { name: '发送', exact: true }).tap();
  await expect(page.getByTestId('planning-activity-block').last()).toHaveAttribute('data-state', 'running');
  await summary.getByRole('link', { name: '查看行程' }).tap();
  await expect(itineraryItem).toBeVisible();
  await page.getByRole('link', { name: '返回会话' }).tap();
  expect((await request.post(fakeURL + '/control/release')).ok()).toBeTruthy();
  await expect(summary).toBeVisible();
  await expect(page.getByTestId('planning-activity-block').last()).toHaveAttribute('data-state', 'terminal');
  await summary.getByRole('link', { name: '查看行程' }).tap();
  await expect(page.getByRole('heading', { name: '厦门博物馆', exact: true })).toBeVisible();
  await page.getByRole('link', { name: '返回会话' }).tap();
  expect(turnRequests).toBe(4);

  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'failure' } })).ok()).toBeTruthy();
  await send(page, '保留第一天和酒店，只把第二天下午改成室内活动');
  expect((await request.post(fakeURL + '/control/release')).ok()).toBeTruthy();
  await expect(page.getByRole('button', { name: '重试生成', exact: true })).toBeVisible();
  await page.getByRole('link', { name: '查看行程' }).tap();
  await expect(page.getByRole('heading', { name: '厦门博物馆', exact: true })).toBeVisible();
  await page.getByRole('link', { name: '返回会话' }).tap();

  await navigation.tap();
  await menu.getByRole('button', { name: '新建规划' }).tap();
  await expect(page).toHaveURL(frontendURL + '/');
  await expect(menu).toBeHidden();
  await expect(input).toBeEmpty();
  await expect(page.getByRole('button', { name: '开始规划' })).toBeVisible();
  await expect(current).toBeHidden();
  await navigation.tap();
  await expect(menu.getByRole('button', { name: '新建规划' })).toBeDisabled();
  await current.tap();
  await expect(page).toHaveURL(frontendURL + `/conversations/${id}`);
  await expect(menu).toBeHidden();
  await expect(page.getByRole('link', { name: '查看行程' })).toBeVisible();

  const conversationEndpoint = `${apiURL}/api/v1/conversations/${id}`;
  await page.route(conversationEndpoint, route => route.abort(), { times: 1 });
  await page.getByRole('link', { name: '查看行程' }).tap();
  await expect(page.getByText('加载会话失败')).toBeVisible();
  await expect(page.getByRole('link', { name: '返回新对话' })).toBeHidden();
  await page.getByRole('link', { name: '返回会话' }).tap();
  await expect(page).toHaveURL(frontendURL + `/conversations/${id}`);

  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } })).ok()).toBeTruthy();
  await send(page, '保留第一天和酒店，只把第二天下午改成室内活动');
  await expect(page.getByTestId('planning-activity-block').last()).toHaveAttribute('data-state', 'running');
  await input.fill('待发送的补充要求');
  await queueSend.tap();
  await input.fill('还未提交的草稿');
  await page.getByRole('button', { name: '停止', exact: true }).tap();
  await expect(input).toHaveValue('还未提交的草稿');
  await page.getByRole('button', { name: '已保留 2 条' }).tap();
  await expect(page.getByRole('textbox', { name: '保留的消息' }).last()).toHaveValue('待发送的补充要求');
  expect((await request.post(fakeURL + '/control/release')).ok()).toBeTruthy();
});

test('登录、澄清、生成、刷新和重新进入均使用真实持久化结果', async ({ page, request }, testInfo) => {
  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } })).ok()).toBeTruthy();
  await page.setViewportSize({ width: 1280, height: 600 });
  let generationStartedAt = 0;
  const id = await confirmPlanning(page, 'success@tripilot.example', () => { generationStartedAt = Date.now(); });
  const process = page.getByTestId('planning-activity-block');
  await expect(process.locator('button[aria-expanded]')).toHaveAttribute('aria-expanded', 'false');
  await process.locator('button[aria-expanded]').click();
  await expect(process.locator('ol li:not(:has(li))').first()).toBeVisible();
  const viewport = page.locator('[data-slot="aui_thread-viewport"]');
  await viewport.evaluate(element => { element.scrollTop = 0; element.dispatchEvent(new Event('scroll')); });
  expect((await request.post(fakeURL + '/control/release')).ok()).toBeTruthy();
  await expect(page.getByTestId('conversation-header')).toContainText('已生成');
  const observedGenerationDurationMs = Date.now() - generationStartedAt;
  const days = page.getByTestId('plan-day-section');
  await expect(days).toHaveCount(2);
  await expect(days.nth(0)).toContainText('2099年5月1日');
  await expect(days.nth(0)).toContainText('鼓浪屿');
  await expect(days.nth(1)).toContainText('2099年5月2日');
  await expect(days.nth(1)).toContainText('南普陀寺');
  await expect(page.getByTestId('plan-day-cover-placeholder')).toHaveCount(2);
  await expect(page.getByTestId('generation-progress-card')).toHaveCount(0);
  await expect(process).toHaveAttribute('data-state', 'terminal');
  await expect.poll(() => process.evaluate(element => {
    const reply = element.closest('[data-role="assistant"]');
    return Boolean(reply?.querySelector('[data-testid="plan-day-section"]')) && !reply?.querySelector('[data-slot="aui_thread-composer-footer"]');
  })).toBe(true);
  await expect(process.locator('button[aria-expanded]')).toHaveAttribute('aria-expanded', 'false');
  await expect.poll(() => viewport.evaluate(element => element.scrollTop)).toBe(0);
  await process.locator('button[aria-expanded]').click();
  const runsResponse = await page.context().request.get(apiURL + `/api/v1/conversations/${id}/planning-runs`);
  expect(runsResponse.ok()).toBeTruthy();
  const runs = await runsResponse.json();
  expect(runs.items).toHaveLength(1);
  expect(runs.items[0].state).toBe('succeeded');
  await expect(process).toHaveAttribute('data-run-id', runs.items[0].run_id);
  const activitiesResponse = await page.context().request.get(apiURL + `/api/v1/trips/${runs.items[0].trip_id}/runs/${runs.items[0].run_id}/activities`);
  expect(activitiesResponse.ok()).toBeTruthy();
  const history = await activitiesResponse.json();
  expect(history.items.length).toBeGreaterThan(0);
  expect(history.has_more).toBe(false);
  expect(history.run_state).toBe('succeeded');
  const activityCount = new Set(history.items.map((item: { activity_id: string }) => item.activity_id)).size;
  await expect(process.locator('ol li:not(:has(li))')).toHaveCount(activityCount);
  const activityTexts = await process.locator('ol li:not(:has(li))').allTextContents();
  await process.screenshot({ path: path.join(results, 'planning-process-expanded.png') });
  const before = await (await request.get(fakeURL + '/control/records')).json() as Records;
  expect(before.violations).toEqual([]);
  expect(before.calls.some((call) => call.kind === 'mcp' && call.method === 'tools/call')).toBeTruthy();
  expect(before.calls.some((call) => call.stage === 'generation_plan')).toBeTruthy();
  await page.reload();
  await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
  await expect(process.locator('button[aria-expanded]')).toHaveAttribute('aria-expanded', 'false');
  await process.locator('button[aria-expanded]').focus();
  await page.keyboard.press('Enter');
  await expect(process.locator('ol li:not(:has(li))')).toHaveCount(activityCount);
  expect(await process.locator('ol li:not(:has(li))').allTextContents()).toEqual(activityTexts);
  await expect(page.getByRole('textbox', { name: 'Message input' })).toBeEnabled();
  await page.getByRole('button', { name: '＋ 新建会话', exact: true }).click();
  await expect(page).toHaveURL(frontendURL + '/');
  await page.locator(`aside a[href="/conversations/${id}"]`).click();
  await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
  await page.getByRole('link', { name: '查看行程 →' }).click();
  await expect(page).toHaveURL(new RegExp(`/conversations/${id}\\?readonly=1$`));
  await expect(page.getByText('鼓浪屿', { exact: false })).toBeVisible();
  await expect(page.getByText('南普陀寺', { exact: false })).toBeVisible();
  const after = await (await request.get(fakeURL + '/control/records')).json() as Records;
  expect(after.calls).toEqual(before.calls);
  expect(after.violations).toEqual([]);
  const persisted = inspectDatabase('success@tripilot.example', id, 'generated');
  expect(persisted.days).toBe(2);
  expect(persisted.items).toBeGreaterThanOrEqual(2);
  const supplierCounts = (records: Records) => ({
    llm: records.calls.filter(call => call.kind === 'llm').length,
    mcpTools: records.calls.filter(call => call.kind === 'mcp' && call.method === 'tools/call').length,
    mcpAll: records.calls.filter(call => call.kind === 'mcp').length,
  });
  const evidence = {
    conversationId: id, runId: runs.items[0].run_id,
    persistedEventCount: history.items.length, uniqueActivities: activityCount,
    observedGenerationDurationMs, observedDurationIncludesIntentionalSupplierGate: true,
    serverGenerationDurationMs: Date.parse(runs.items[0].finished_at) - Date.parse(runs.items[0].started_at),
    supplierCallsBeforeReplay: supplierCounts(before), supplierCallsAfterReplay: supplierCounts(after),
    persisted,
  };
  fs.writeFileSync(path.join(results, 'planning-activity-evidence.json'), JSON.stringify(evidence, null, 2));
  await testInfo.attach('calls-and-persistence', { body: JSON.stringify({ records: after, ...evidence }), contentType: 'application/json' });

  // Explicit full-reorder intent exercises a real second round.
  await page.goto(`/conversations/${id}`);
  await send(page, '重新规划整个行程');
  await expect(page.getByTestId('planning-activity-block')).toHaveCount(2);
  await expect(page.getByTestId('planning-activity-block').nth(1)).toHaveAttribute('data-state', 'terminal');
  await expect.poll(() => page.getByTestId('planning-activity-block').evaluateAll(blocks => {
    const replies = blocks.map(block => block.closest('[data-role="assistant"]'));
    return replies.every(Boolean) && replies[0] !== replies[1] &&
      replies[0]?.querySelectorAll('[data-testid="plan-day-section"]').length === 2 &&
      replies[1]?.querySelectorAll('[data-testid="plan-day-section"]').length === 2;
  })).toBe(true);
  const secondRunsResponse = await page.context().request.get(apiURL + `/api/v1/conversations/${id}/planning-runs`);
  expect(secondRunsResponse.ok()).toBeTruthy();
  const secondRuns = await secondRunsResponse.json();
  expect(secondRuns.items).toHaveLength(2);
  expect(new Set(secondRuns.items.map((item: { run_id: string }) => item.run_id)).size).toBe(2);
  expect(secondRuns.items.every((item: { state: string }) => item.state === 'succeeded')).toBe(true);
  const beforeSecondReplay = await (await request.get(fakeURL + '/control/records')).json() as Records;
  await page.reload();
  const historyBlocks = page.getByTestId('planning-activity-block');
  await expect(historyBlocks).toHaveCount(2);
  await expect(page.getByTestId('published-itinerary')).toHaveCount(2);
  await expect(page.getByTestId('plan-day-section')).toHaveCount(4);
  for (const historicalRun of secondRuns.items) {
    // Locate by the durable run identity rather than list ordering.
    const byId = page.locator(`[data-testid="planning-activity-block"][data-run-id="${historicalRun.run_id}"]`);
    await expect(byId).toHaveAttribute('data-state', 'terminal');
    await expect(page.locator(`[data-testid="published-itinerary"][data-version-id="${historicalRun.result_version_id}"]`)).toHaveCount(1);
    await byId.locator('button[aria-expanded]').click();
    await expect(byId.locator('ol li:not(:has(li))').first()).toBeVisible();
  }
  const afterSecondReplay = await (await request.get(fakeURL + '/control/records')).json() as Records;
  expect(afterSecondReplay.calls).toEqual(beforeSecondReplay.calls);
  expect(afterSecondReplay.violations).toEqual([]);
  fs.writeFileSync(path.join(results, 'planning-two-round-evidence.json'), JSON.stringify({
    runIds: secondRuns.items.map((item: { run_id: string }) => item.run_id),
    supplierCallsBeforeReplay: supplierCounts(beforeSecondReplay), supplierCallsAfterReplay: supplierCounts(afterSecondReplay),
  }, null, 2));
});

test('Worker 生成失败传递到页面且刷新后保留失败消息', async ({ page, request }, testInfo) => {
  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'failure' } })).ok()).toBeTruthy();
  const id = await confirmPlanning(page, 'failure@tripilot.example');
  expect((await request.post(fakeURL + '/control/release')).ok()).toBeTruthy();
  await expect(page.getByTestId('conversation-header')).toContainText('生成失败');
  await expect(page.getByTestId('generation-progress-card')).toHaveCount(0);
  await expect(page.getByTestId('planning-activity-block')).toHaveAttribute('data-state', 'terminal');
  await expect(page.getByRole('textbox', { name: 'Message input' })).toBeEnabled();
  await expect(page.getByRole('button', { name: '重试生成', exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByTestId('conversation-header')).toContainText('生成失败');
  await expect(page.getByRole('button', { name: '重试生成', exact: true })).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Message input' })).toBeEnabled();
  const persisted = inspectDatabase('failure@tripilot.example', id, 'failed');
  expect(persisted.failure_messages).toBeGreaterThan(0);
  const records = await (await request.get(fakeURL + '/control/records')).json() as Records;
  expect(records.violations).toEqual([]);
  expect(records.calls.some((call) => call.stage === 'generation_tools')).toBeTruthy();
  await testInfo.attach('calls-and-persistence', { body: JSON.stringify({ records, persisted }), contentType: 'application/json' });
});

function accountSnapshot(email: string, exhaust = false) {
  const output = execFileSync(path.join(root, 'backend/.venv/bin/python'), [
    '-m', 'tests.browser_support.data', 'snapshot', '--email', email,
    ...(exhaust ? ['--exhaust'] : []),
  ], { cwd: path.join(root, 'backend'), env: process.env, encoding: 'utf8', timeout: 15_000 });
  return JSON.parse(output.trim().split('\n').at(-1)!);
}

async function login(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('邮箱').fill(email);
  await page.getByLabel('密码', { exact: true }).fill('E2e-password-2099!');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page).toHaveURL(frontendURL + '/');
}

test('注册关闭且不可信来源在业务和模型调用前被拒绝', async ({ page, request }, testInfo) => {
  await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } });
  await page.goto('/login');
  await expect(page.getByRole('link', { name: /注册|忘记密码/ })).toHaveCount(0);
  await page.goto('/register');
  await expect(page.getByText('注册暂未开放')).toBeVisible();
  await expect(page.getByLabel('邮箱')).toHaveCount(0);
  await page.getByRole('link', { name: '返回登录' }).click();
  const email = 'closed@tripilot.example';
  const registration = await request.post(apiURL + '/api/v1/auth/register', {
    headers: { Origin: frontendURL }, data: { email, password: 'E2e-password-2099!', name: 'closed' },
  });
  expect(registration.status()).toBe(403);
  expect(await registration.json()).toMatchObject({ error: 'registration_closed' });
  expect(registration.headers()['set-cookie']).toBeUndefined();
  expect(accountSnapshot(email).account_exists).toBe(false);
  await login(page, 'session@tripilot.example');
  const before = accountSnapshot('session@tripilot.example');
  const denied = await page.context().request.post(apiURL + '/api/v1/trips/parse', {
    headers: { Origin: 'https://untrusted.example' }, data: { text: '厦门两日游' },
  });
  expect(denied.status()).toBe(403);
  expect(await denied.json()).toMatchObject({ error: 'untrusted_origin' });
  expect(accountSnapshot('session@tripilot.example')).toEqual(before);
  const records = await (await request.get(fakeURL + '/control/records')).json() as Records;
  expect(records.calls).toEqual([]);
  expect(records.violations).toEqual([]);
  fs.writeFileSync(path.join(results, 'source-denial-evidence.json'), JSON.stringify({ records, before }, null, 2));
  await testInfo.attach('source-and-registration-denial', { body: JSON.stringify({ records, before }), contentType: 'application/json' });
});

test('生成中途额度用尽持久化失败并恢复输入，个人用量匹配真实出站', async ({ page, request }, testInfo) => {
  await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } });
  const id = await confirmPlanning(page, 'quota@tripilot.example');
  await expect.poll(async () => {
    const records = await (await request.get(fakeURL + '/control/records')).json() as Records;
    return records.calls.filter((call) => call.kind === 'llm' && call.stage?.startsWith('generation_')).length;
  }).toBe(1);
  const admitted = await (await request.get(fakeURL + '/control/records')).json() as Records;
  const counted = accountSnapshot('quota@tripilot.example');
  expect(counted.used).toBe(admitted.calls.filter((call) => call.kind === 'llm').length);
  await page.getByRole('button', { name: '设置' }).click();
  const usageResponse = await page.context().request.get(apiURL + '/api/v1/usage/me');
  expect(usageResponse.status()).toBe(200);
  const usage = await usageResponse.json();
  expect(usage).toMatchObject({ used: counted.used, limit: 1000, remaining: 1000 - counted.used });
  expect(usage.reset_at).toMatch(/(?:\+00:00|Z)$/);
  const localReset = await page.evaluate((value) => new Date(value).toLocaleString(), usage.reset_at);
  await expect(page.getByTestId('model-usage')).toContainText(`已用 ${counted.used} / 1000 · 剩余 ${1000 - counted.used}`);
  await expect(page.getByTestId('usage-reset-time')).toContainText(localReset);
  await page.screenshot({ path: path.join(results, 'account-usage.png') });
  await page.keyboard.press('Escape');
  const exhausted = accountSnapshot('quota@tripilot.example', true);
  expect(exhausted.used).toBe(1000);
  await request.post(fakeURL + '/control/release');
  await expect(page.getByTestId('conversation-header')).toContainText('生成失败');
  await expect(page.getByTestId('generation-progress-card')).toHaveCount(0);
  await expect(page.getByTestId('planning-activity-block')).toHaveAttribute('data-state', 'terminal');
  await expect(page.getByTestId('generation-failure-bubble')).toContainText('额度');
  await expect(page.getByTestId('quota-recovery-time')).toContainText(localReset);
  await expect(page.getByRole('textbox', { name: 'Message input' })).toBeEnabled();
  await page.reload();
  await expect(page.getByTestId('generation-failure-bubble')).toContainText('额度');
  await expect(page.getByTestId('quota-recovery-time')).toContainText(localReset);
  await expect(page.getByRole('textbox', { name: 'Message input' })).toBeEnabled();
  await page.screenshot({ path: path.join(results, 'quota-recovery.png') });
  const after = await (await request.get(fakeURL + '/control/records')).json() as Records;
  expect(after.calls.filter((call) => call.kind === 'llm')).toEqual(admitted.calls.filter((call) => call.kind === 'llm'));
  expect(after.violations).toEqual([]);
  expect(accountSnapshot('quota@tripilot.example')).toEqual(exhausted);
  const persisted = inspectDatabase('quota@tripilot.example', id, 'failed');
  expect(persisted.failure_messages).toBe(1);
  fs.writeFileSync(path.join(results, 'quota-evidence.json'), JSON.stringify({ admitted, after, counted, usage, exhausted, persisted }, null, 2));
  await testInfo.attach('quota-calls-and-persistence', { body: JSON.stringify({ admitted, after, counted, usage, persisted }), contentType: 'application/json' });
});

test('另一页面退出后受保护请求401清除页面和旧Cookie权限', async ({ page, context, request }) => {
  await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } });
  await login(page, 'session@tripilot.example');
  await send(page, '想去厦门玩两天，两人同行，喜欢文化');
  await expect(page).toHaveURL(/\/conversations\/[0-9a-f-]+$/);
  await expect(page.getByText('打算什么时候出发、玩几天？', { exact: false })).toBeVisible();
  const conversationURL = page.url();
  const other = await context.newPage();
  await other.goto(conversationURL);
  await expect(other.getByTestId('conversation-header')).toBeVisible();
  await expect(other.getByRole('textbox', { name: 'Message input' })).toBeEnabled();
  const copiedCookies = (await context.cookies(apiURL + '/api/v1/usage/me')).map((cookie) => `${cookie.name}=${cookie.value}`).join('; ');
  expect(copiedCookies).toContain('access_token=');
  await page.getByRole('button', { name: '设置' }).click();
  await page.getByRole('menuitem', { name: '退出登录' }).click();
  await expect(page).toHaveURL(/\/login$/);
  const unauthorized = other.waitForResponse(
    (response) =>
      (response.url().endsWith('/usage/me') || response.url().endsWith('/internal/knowledge-evals/access')) &&
      response.status() === 401,
  );
  await other.getByRole('button', { name: '设置' }).click();
  await unauthorized;
  await expect(other).toHaveURL(/\/login$/);
  await expect(other.getByTestId('conversation-header')).toHaveCount(0);
  await expect(other.getByRole('textbox', { name: 'Message input' })).toHaveCount(0);
  await expect(other.locator('aside')).toHaveCount(0);
  expect((await request.get(apiURL + '/api/v1/usage/me', { headers: { Cookie: copiedCookies } })).status()).toBe(401);
});

for (const oldStatus of [200, 401]) {
  test(`同源双页面延迟真实refresh${oldStatus}不会覆盖新登录Cookie`, async ({ page, context, request }, testInfo) => {
    await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } });
    await login(page, 'cookie-old@tripilot.example');
    const oldResource = await context.request.post(apiURL + '/api/v1/conversations', {
      headers: { Origin: frontendURL }, data: {},
    });
    expect(oldResource.ok()).toBeTruthy();
    const oldConversation = await oldResource.json();
    const other = await context.newPage();
    const otherInitialized = other.waitForResponse((response) => response.url().endsWith('/auth/refresh'));
    await other.goto('/login');
    expect((await otherInitialized).status()).toBe(200);
    await expect(other.getByLabel('邮箱')).toBeVisible();
    if (oldStatus === 401) {
      const refresh = (await context.cookies(apiURL + '/api/v1/auth/refresh')).find(cookie => cookie.name === 'refresh_token');
      expect(refresh).toBeDefined();
      await context.addCookies([{ ...refresh!, value: 'invalid-old-refresh' }]);
    }
    let release!: () => void;
    const held = new Promise<void>(resolve => { release = resolve; });
    let observedStatus = 0;
    let notifyResponse!: () => void;
    const responseReady = new Promise<void>(resolve => { notifyResponse = resolve; });
    // Delay delivery of the unchanged actual API response, including its real
    // Set-Cookie headers. No business status, data, or auth result is invented.
    await page.route(apiURL + '/api/v1/auth/refresh', async route => {
      const response = await route.fetch({ maxRetries: 0 });
      observedStatus = response.status();
      notifyResponse();
      await held;
      await route.fulfill({ response });
    });
    let newLoginStarted = false;
    other.on('request', req => { if (req.url().endsWith('/auth/login')) newLoginStarted = true; });
    const newLoginResponse = other.waitForResponse(response => response.url().endsWith('/auth/login'));
    await page.reload();
    await responseReady;
    try {
      expect(observedStatus).toBe(oldStatus);
      await other.getByLabel('邮箱').fill('cookie-new@tripilot.example');
      await other.getByLabel('密码', { exact: true }).fill('E2e-password-2099!');
      await other.getByRole('button', { name: '登录', exact: true }).click();
      await expect.poll(async () => other.evaluate(async () => {
        const locks = await navigator.locks.query();
        return locks.pending?.filter(lock => lock.name === 'tripilot-auth-cookie-writer').length ?? 0;
      })).toBe(1);
      expect(newLoginStarted).toBe(false);
    } finally {
      release();
    }
    const actualLogin = await newLoginResponse;
    expect(actualLogin.status()).toBe(200);
    const newUser = await actualLogin.json();
    expect(newUser.email).toBe('cookie-new@tripilot.example');
    await expect(other).toHaveURL(frontendURL + '/');
    const access = (await context.cookies(apiURL + '/api/v1/conversations')).find(cookie => cookie.name === 'access_token');
    expect(access).toBeDefined();
    const cookieActor = JSON.parse(Buffer.from(access!.value.split('.')[1], 'base64url').toString()).sub;
    expect(cookieActor).toBe(newUser.id);
    expect((await context.request.get(apiURL + `/api/v1/conversations/${oldConversation.id}`)).status()).toBe(404);
    const created = await context.request.post(apiURL + '/api/v1/conversations', {
      headers: { Origin: frontendURL }, data: {},
    });
    expect(created.ok()).toBeTruthy();
    const resource = await created.json();
    const actualDetail = await context.request.get(apiURL + `/api/v1/conversations/${resource.id}`);
    expect(actualDetail.status()).toBe(200);
    expect((await actualDetail.json()).user_id).toBe(newUser.id);
    const records = await (await request.get(fakeURL + '/control/records')).json() as Records;
    expect(records.calls).toEqual([]);
    expect(records.violations).toEqual([]);
    const evidence = { oldStatus, newLoginStartedBeforeRelease: false, cookieActor, newActor: newUser.id, ownedConversation: resource.id, oldResourceDenied: true, records };
    fs.writeFileSync(path.join(results, `cross-page-cookie-${oldStatus}.json`), JSON.stringify(evidence, null, 2));
    await testInfo.attach(`cross-page-cookie-${oldStatus}`, {
      body: JSON.stringify(evidence),
      contentType: 'application/json',
    });
    await other.close();
  });
}


test('局部修改保留原方案并展示与持久化一致的版本差异，失败不破坏新版本', async ({ page, request }, testInfo) => {
  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } })).ok()).toBeTruthy();
  const id = await confirmPlanning(page, 'success@tripilot.example');
  await request.post(fakeURL + '/control/release');
  await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
  const api = page.context().request;
  const conversation = await (await api.get(apiURL + `/api/v1/conversations/${id}`)).json();
  const tripURL = apiURL + `/api/v1/trips/${conversation.trip_id}`;
  const original = await (await api.get(tripURL)).json();
  expect(original.current_version_id).toBeTruthy();
  await expect(page.getByText('海边散步', { exact: false })).toBeVisible();
  await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } });
  await send(page, '保留第一天和酒店，只把第二天下午改成室内活动');
  await expect(page.getByTestId('planning-activity-block')).toHaveCount(2);
  await expect(page.getByTestId('planning-activity-block').last()).toHaveAttribute('data-state', 'running');
  await expect(page.getByText('海边散步', { exact: false })).toBeVisible();
  await expect(page.getByRole('link', { name: '查看行程 →' })).toBeVisible();
  const whileRunning = await (await api.get(tripURL)).json();
  expect(whileRunning.status).toBe('GENERATED');
  expect(whileRunning.current_version_id).toBe(original.current_version_id);
  expect(whileRunning.days).toEqual(original.days);
  const originalTab = await page.context().newPage();
  await originalTab.goto(`/conversations/${id}?readonly=1`);
  await expect(originalTab.getByRole('heading', { name: '海边散步', exact: true })).toBeVisible();
  await originalTab.close();
  await request.post(fakeURL + '/control/release');
  await expect(page.getByTestId('planning-activity-block').last()).toHaveAttribute('data-state', 'terminal');
  await expect(page.getByTestId('plan-day-section').last()).toContainText('厦门博物馆');
  const updated = await (await api.get(tripURL)).json();
  expect(updated.current_version_id).not.toBe(original.current_version_id);
  expect(updated.days[0]).toEqual(original.days[0]);
  const withoutOrder = (item: Record<string, unknown>) => Object.fromEntries(Object.entries(item).filter(([key]) => key !== 'order'));
  const untouched = original.days[1].items.filter((item: { name: string }) => item.name !== '海边散步');
  expect(updated.days[1].items.filter((item: { id: string }) => untouched.some((old: { id: string }) => old.id === item.id)).map(withoutOrder)).toEqual(untouched.map(withoutOrder));
  await page.getByRole('button', { name: '查看本次差异' }).click();
  await expect(page.getByText('修改前：海边散步')).toBeVisible();
  await expect(page.getByText('修改后：厦门博物馆')).toBeVisible();
  await expect(page.getByRole('region', { name: '本次差异' })).toContainText('替换');
  const difference = await (await api.get(tripURL + `/versions/${updated.current_version_id}/diff`)).json();
  expect(difference.from_version_id).toBe(original.current_version_id);
  expect(difference.changes).toHaveLength(1);
  expect(difference.changes[0]).toMatchObject({ kind: 'replaced', day_number: 2, period: 'afternoon', before: { name: '海边散步' }, after: { name: '厦门博物馆' } });
  const originalSnapshot = await (await api.get(tripURL + `/versions/${original.current_version_id}`)).json();
  const snapshotDays = originalSnapshot.snapshot.days.map((day: { items: Record<string, unknown>[] }) => ({
    ...day,
    items: day.items.map(item => ({ knowledge_evidence: [], knowledge_unknowns: [], ...item })),
  }));
  expect(snapshotDays).toEqual(original.days);
  await page.screenshot({ path: path.join(results, 'partial-revision-diff.png'), fullPage: true });
  await page.reload();
  await page.getByRole('button', { name: '查看本次差异' }).click();
  await expect(page.getByText('修改前：海边散步')).toBeVisible();
  await expect(page.getByTestId('plan-day-section')).toHaveCount(4);
  await expect(page.locator(`[data-version-id="${original.current_version_id}"]`)).toContainText('海边散步');
  await expect(page.locator(`[data-version-id="${updated.current_version_id}"]`)).toContainText('厦门博物馆');
  await request.post(fakeURL + '/control/reset', { data: { scenario: 'failure' } });
  await send(page, '保留第一天和酒店，只把第二天下午改成室内活动');
  await request.post(fakeURL + '/control/release');
  await expect(page.getByRole('button', { name: '重试生成', exact: true })).toBeVisible();
  const afterFailure = await (await api.get(tripURL)).json();
  expect(afterFailure.current_version_id).toBe(updated.current_version_id);
  expect(afterFailure.days).toEqual(updated.days);
  await expect(page.getByRole('link', { name: '查看行程 →' })).toBeVisible();
  await page.reload();
  await expect(page.getByTestId('plan-day-section').last()).toContainText('厦门博物馆');
  await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } });
  await send(page, '保留第一天和酒店，只把第二天下午改成室内活动');
  await expect(page.getByTestId('planning-activity-block').last()).toHaveAttribute('data-state', 'running');
  await page.getByRole('button', { name: 'Stop generating', exact: true }).click();
  await request.post(fakeURL + '/control/release');
  await expect(page.getByRole('button', { name: '发送', exact: true })).toBeVisible();
  await expect(page.getByTestId('plan-day-section').last()).toContainText('厦门博物馆');
  await expect.poll(async () => (await (await api.get(tripURL)).json()).current_version_id).toBe(updated.current_version_id);
  await page.reload();
  await expect(page.getByTestId('plan-day-section').last()).toContainText('厦门博物馆');
  expect((await (await api.get(tripURL)).json()).days).toEqual(updated.days);
  const records = await (await request.get(fakeURL + '/control/records')).json();
  expect(records.violations).toEqual([]);
  await testInfo.attach('partial-revision-persistence', { body: JSON.stringify({ original, updated, difference, afterFailure }), contentType: 'application/json' });
});


test('排除景点的修改先澄清范围，追问可承接，明确整日后发布受约束的新版本', async ({ page, request }) => {
  await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } });
  const id = await confirmPlanning(page, 'exclusion@tripilot.example');
  await request.post(fakeURL + '/control/release');
  await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
  const api = page.context().request;
  const detail = await (await api.get(apiURL + `/api/v1/conversations/${id}`)).json();
  const tripURL = apiURL + `/api/v1/trips/${detail.trip_id}`;
  const before = await (await api.get(tripURL)).json();
  await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } });
  await send(page, '不想去鼓浪屿');
  await expect(page.getByText(/鼓浪屿位于第1天/)).toHaveCount(1);
  await send(page, '需要补充什么信息');
  await expect(page.getByText(/鼓浪屿位于第1天/)).toHaveCount(2);
  const clarificationRecords: Records = await (await request.get(fakeURL + '/control/records')).json();
  expect(clarificationRecords.calls).toHaveLength(0);
  expect((await (await api.get(tripURL)).json()).current_version_id).toBe(before.current_version_id);
  await page.reload();
  await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
  await send(page, '修改第一天全天，移除鼓浪屿并换成其他活动，保留酒店。');
  await expect(page.getByTestId('planning-activity-block').last()).toHaveAttribute('data-state', 'running');
  expect((await (await api.get(tripURL)).json()).days).toEqual(before.days);
  await request.post(fakeURL + '/control/release');
  await expect(page.getByRole('region', { name: '当前行程方案', exact: true }).getByTestId('plan-day-section').first()).toContainText('厦门博物馆');
  const after = await (await api.get(tripURL)).json();
  expect(after.current_version_id).not.toBe(before.current_version_id);
  expect(after.days[1]).toEqual(before.days[1]);
  expect(JSON.stringify(after.days[0].items)).not.toContain('鼓浪屿');
  const businessFields = (item: Record<string, unknown>) => Object.fromEntries(Object.entries(item).filter(([key]) => key !== 'order'));
  expect(businessFields(after.days[0].items.find((item: { type: string }) => item.type === 'hotel'))).toEqual(businessFields(before.days[0].items.find((item: { type: string }) => item.type === 'hotel')));
  await page.getByRole('button', { name: '查看本次差异' }).click();
  await expect(page.getByText('修改前：鼓浪屿')).toBeVisible();
  await expect(page.getByText('修改后：厦门博物馆')).toBeVisible();
  await page.reload();
  await expect(page.getByRole('region', { name: '当前行程方案', exact: true }).getByTestId('plan-day-section').first()).toContainText('厦门博物馆');
  const records: Records = await (await request.get(fakeURL + '/control/records')).json();
  expect(records.violations).toEqual([]);
});
