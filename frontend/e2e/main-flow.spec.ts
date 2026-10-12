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
    response.url().includes('/turns') && response.request().method() === 'POST');
  await page.getByRole('button', { name: '发送', exact: true }).click();
  expect((await turn).ok()).toBeTruthy();
}

async function confirmPlanning(page: Page, email: string) {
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
  await send(page, '没问题，开始安排吧');
  await expect(page.getByTestId('generation-progress-card')).toBeVisible();
  await expect(page.getByTestId('generation-progress-card')).toContainText('正在生成行程');
  return new URL(page.url()).pathname.split('/')[2];
}

function inspectDatabase(email: string, id: string, status: 'generated' | 'failed') {
  const output = execFileSync(path.join(root, 'backend/.venv/bin/python'), [
    '-m', 'tests.browser_support.data', 'check', '--email', email,
    '--conversation-id', id, '--status', status,
  ], { cwd: path.join(root, 'backend'), env: process.env, encoding: 'utf8', timeout: 15_000 });
  return JSON.parse(output.trim().split('\n').at(-1)!);
}

test('登录、澄清、生成、刷新和重新进入均使用真实持久化结果', async ({ page, request }, testInfo) => {
  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'success' } })).ok()).toBeTruthy();
  const id = await confirmPlanning(page, 'success@tripilot.example');
  expect((await request.post(fakeURL + '/control/release')).ok()).toBeTruthy();
  await expect(page.getByTestId('conversation-header')).toContainText('已生成');
  const days = page.getByTestId('plan-day-section');
  await expect(days).toHaveCount(2);
  await expect(days.nth(0)).toContainText('2099年5月1日');
  await expect(days.nth(0)).toContainText('鼓浪屿');
  await expect(days.nth(1)).toContainText('2099年5月2日');
  await expect(days.nth(1)).toContainText('南普陀寺');
  await expect(page.getByTestId('plan-day-cover-placeholder')).toHaveCount(2);
  await expect(page.getByTestId('generation-progress-card')).toHaveCount(0);
  const before = await (await request.get(fakeURL + '/control/records')).json() as Records;
  expect(before.violations).toEqual([]);
  expect(before.calls.some((call) => call.kind === 'mcp' && call.method === 'tools/call')).toBeTruthy();
  expect(before.calls.some((call) => call.stage === 'generation_plan')).toBeTruthy();
  await page.reload();
  await expect(page.getByTestId('plan-day-section')).toHaveCount(2);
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
  expect(persisted.days).toBe(99);
  expect(persisted.items).toBeGreaterThanOrEqual(2);
  await testInfo.attach('calls-and-persistence', { body: JSON.stringify({ records: after, persisted }), contentType: 'application/json' });
});

test('Worker 生成失败传递到页面且刷新后保留失败消息', async ({ page, request }, testInfo) => {
  expect((await request.post(fakeURL + '/control/reset', { data: { scenario: 'failure' } })).ok()).toBeTruthy();
  const id = await confirmPlanning(page, 'failure@tripilot.example');
  expect((await request.post(fakeURL + '/control/release')).ok()).toBeTruthy();
  await expect(page.getByTestId('conversation-header')).toContainText('生成失败');
  await expect(page.getByTestId('generation-progress-card')).toHaveCount(0);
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
