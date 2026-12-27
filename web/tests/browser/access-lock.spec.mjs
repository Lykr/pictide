import { test, expect } from './fixtures.mjs';

test('page password lock blocks data before unlock and restores after unlock and disable', async ({ page, context, browser, baseURL }) => {
  await context.addInitScript(() => localStorage.setItem('pictide.first-run-guide.v1', JSON.stringify({ version: 1, status: 'dismissed' })));
  await page.request.put('/api/settings/general', { data: { language: 'en', theme: 'dark' } });
  await page.goto('/#settings/general');

  const section = page.locator('[data-access-lock-settings]');
  await expect(section).toBeVisible();
  await section.getByRole('button', { name: 'Enable password lock' }).click();
  await page.locator('#access-lock-new').fill('pictide-lock-1');
  await page.locator('#access-lock-confirm').fill('pictide-lock-1');
  await section.locator('button[type="submit"]').click();
  await expect(section.getByRole('button', { name: 'Lock now' })).toBeVisible();

  // Lock from sidebar and verify workspace unmounts cleanly.
  await page.locator('.sidebar button[aria-label="Lock page"]').click();
  await expect(page.locator('[data-access-lock-screen]')).toBeVisible();
  await expect(page.locator('#app-workspace')).toHaveCount(0);

  // Fresh browser context has no session cookie and must not request /api/bootstrap or /api/events.
  const fresh = await browser.newContext({ baseURL });
  const freshPage = await fresh.newPage();
  const leaked = [];
  freshPage.on('request', req => {
    const pathname = new URL(req.url()).pathname;
    if (pathname === '/api/bootstrap' || pathname === '/api/events') leaked.push(pathname);
  });
  try {
    await freshPage.goto('/');
    await expect(freshPage.locator('[data-access-lock-screen]')).toBeVisible();
    expect(leaked).toEqual([]);

    await freshPage.locator('#access-lock-password').fill('wrong-password');
    await freshPage.locator('[data-access-lock-screen] button[type="submit"]').click();
    await expect(freshPage.locator('[data-access-lock-screen] [role="alert"]')).toBeVisible();

    await freshPage.locator('#access-lock-password').fill('pictide-lock-1');
    await freshPage.locator('[data-access-lock-screen] button[type="submit"]').click();
    await expect(freshPage.locator('#app-workspace')).toBeVisible();

    await freshPage.goto('/#settings/general');
    const freshSection = freshPage.locator('[data-access-lock-settings]');
    await freshSection.getByRole('button', { name: 'Disable lock' }).click();
    await freshPage.locator('#access-lock-current').fill('pictide-lock-1');
    await freshSection.locator('button[type="submit"]').click();
    await expect(freshSection.getByRole('button', { name: 'Enable password lock' })).toBeVisible();
  } finally {
    await fresh.close();
  }
});
