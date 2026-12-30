const { test, expect } = require('@playwright/test');

test.beforeEach(async ({ page }) => {
  await page.request.get('/__test/reset');
  await page.goto('/');
});

test.afterEach(async ({ page }, info) => {
  await page.screenshot({ path: info.outputPath('page.png'), fullPage: true });
});

test('opens directly to a readable form without horizontal overflow', async ({ page }) => {
  await expect(page.getByLabel('Mã số sinh viên', { exact: true })).toBeVisible();
  await expect(page.getByLabel('Mật khẩu IUH', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Nhận thông báo', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Hủy nhận thông báo', exact: true })).not.toBeVisible();
  await expect(page.locator('input[name="admin_password"]')).toHaveCount(0);
  const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  expect(fits).toBe(true);
  await page.getByRole('button', { name: 'Hiện mật khẩu iuh', exact: true }).click();
  await expect(page.locator('#password')).toHaveAttribute('type', 'text');
});

test('fresh visitor sees only confirmation, then the saved subscription chooses the action', async ({ page }) => {
  await page.request.get('/__test/reset?fresh=1&subscribed=1');
  await page.goto('/');
  await expect(page.locator('#username')).toHaveValue('');
  await expect(page.locator('#password')).toHaveValue('');
  await expect(page.locator('[data-account-form] button[type=submit]')).toBeVisible();
  await expect(page.locator('[data-notification-controls]')).not.toBeVisible();
  await expect(page.locator('.telegram-test-only')).not.toBeVisible();
  await page.locator('#username').fill('00000000');
  await page.locator('#password').fill('browser-pass');
  await page.locator('[data-account-form] button[type=submit]').click();
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  await page.request.post('/__test/run?manual=1', {headers: {'X-CSRF-Token': csrf}});
  await expect(page.locator('[data-verify-action]')).not.toBeVisible();
  await expect(page.locator('[data-enable-button]')).not.toBeVisible();
  await expect(page.locator('[data-disable-button]')).toBeVisible();
  await page.reload();
  await expect(page.locator('[data-disable-button]')).toBeVisible();
  await page.locator('[data-disable-button]').click();
  await expect(page.locator('[data-enable-button]')).toBeVisible();
  await expect(page.locator('[data-disable-button]')).not.toBeVisible();
  await expect(page.locator('[data-verify-action]')).not.toBeVisible();
});

test('new event sends once; pause and resume skip the paused backlog', async ({ page }) => {
  await page.getByRole('button', { name: 'Nhận thông báo', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Hủy nhận thông báo', exact: true })).toBeEnabled();
  await page.request.post('/__test/run', { headers: { 'X-CSRF-Token': await page.locator('meta[name="csrf-token"]').getAttribute('content') } });
  await page.request.post('/__test/event', { headers: { 'X-CSRF-Token': await page.locator('meta[name="csrf-token"]').getAttribute('content') } });
  await page.request.post('/__test/run', { headers: { 'X-CSRF-Token': await page.locator('meta[name="csrf-token"]').getAttribute('content') } });
  await page.request.post('/__test/run', { headers: { 'X-CSRF-Token': await page.locator('meta[name="csrf-token"]').getAttribute('content') } });
  let state = await (await page.request.get('/__test/state')).json();
  expect(state.counts.sent).toBe(1);
  expect(state.messages.filter(text => text.includes('Hoạt động kiểm thử 2'))).toHaveLength(1);
  await page.getByText('Hoạt động đã lưu', { exact: false }).first().click();
  await expect(page.getByRole('heading', { name: 'Hoạt động kiểm thử 2' })).toBeVisible();
  await page.getByRole('button', { name: 'Hủy nhận thông báo', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Hủy nhận thông báo', exact: true })).not.toBeVisible();
  let csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  await page.request.post('/__test/event', { headers: { 'X-CSRF-Token': csrf } });
  await page.request.post('/__test/run', { headers: { 'X-CSRF-Token': csrf } });
  await page.getByRole('button', { name: 'Nhận thông báo', exact: true }).click();
  csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  await page.request.post('/__test/run', { headers: { 'X-CSRF-Token': csrf } });
  state = await (await page.request.get('/__test/state')).json();
  expect(state.counts.sent).toBe(1);
  expect(state.messages.some(text => text.includes('Hoạt động kiểm thử 3'))).toBe(false);
});

test('Telegram pairing confirms only after Start and updates the page', async ({ page }) => {
  await page.request.get('/__test/reset?unlinked=1');
  await page.goto('/');
  await page.getByRole('button', { name: 'Liên kết Telegram', exact: false }).first().click();
  await expect(page.getByRole('link', { name: 'Mở Telegram và bấm Start', exact: false })).toBeVisible();
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  await page.request.post('/__test/start', { headers: { 'X-CSRF-Token': csrf } });
  await expect(page.locator('.simple-telegram')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Gửi tin thử', exact: false })).toBeVisible();
});

test('account can read IUH before Telegram setup and check button recovers after completion', async ({ page }) => {
  await page.request.get('/__test/reset?no_bot=1');
  await page.goto('/');
  await expect(page.locator('[data-notification-controls]')).not.toBeVisible();
  await page.locator('#username').fill('00000000');
  await page.locator('#password').fill('browser-pass');
  await page.locator('[data-account-form] button[type=submit]').click();
  await expect(page.locator('[data-verification-label]')).toHaveText('Đang đăng nhập IUH…');
  const check = page.getByRole('button', { name: 'Kiểm tra IUH', exact: false });
  await expect(page.locator('#activities')).not.toBeVisible();
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  await page.request.post('/__test/run?manual=1', { headers: { 'X-CSRF-Token': csrf } });
  await expect(page.getByText('Chưa bật nhận thông báo', { exact: true })).toBeVisible();
  await expect(page.locator('[data-verify-action]')).not.toBeVisible();
  await page.locator('#activities > summary').click();
  await expect(check).toBeEnabled();
  const state = await (await page.request.get('/__test/state')).json();
  expect(state.enabled).toBe(false);
  expect(state.messages).toHaveLength(0);
});

test('another tab stopping notifications updates controls without losing account edits', async ({ page, context }) => {
  await page.getByRole('button', { name: 'Nhận thông báo', exact: true }).click();
  const other = await context.newPage();
  await other.goto('/');
  await other.getByRole('button', { name: 'Hủy nhận thông báo', exact: true }).click();
  await other.close();
  await expect(page.getByRole('button', { name: 'Hủy nhận thông báo', exact: true })).not.toBeVisible();
  const enable = page.getByRole('button', { name: 'Nhận thông báo', exact: true });
  await expect(enable).toBeEnabled();
  await enable.click();
  await page.getByLabel('Mã số sinh viên', { exact: true }).fill('00000009');
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  await page.request.post('/__test/run', { headers: { 'X-CSRF-Token': csrf } });
  await page.waitForResponse(response => response.url().endsWith('/api/status') && response.status() === 200);
  await expect(page.locator('[data-verify-action]')).toBeVisible();
  await expect(enable).not.toBeVisible();
  await expect(page.getByLabel('Mật khẩu IUH', { exact: true })).toHaveAttribute('required', '');
});
