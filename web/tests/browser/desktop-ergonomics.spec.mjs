import { test, expect } from './fixtures.mjs';

test.describe('Desktop web UI ergonomics', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('reclaims topbar space, supports Roam shortcuts, independent Generate scroll, Prompts split, and Liked density + range selection', async ({ page, context }, testInfo) => {
    await context.addInitScript(() => localStorage.setItem('pictide.first-run-guide.v1', JSON.stringify({ version: 1, status: 'dismissed' })));
    await page.request.put('/api/settings/general', { data: { language: 'en', theme: 'light' } });
    await page.request.put('/api/settings/roam', { data: { playback_style: 'single', prefetch_count: 0 } });

    // Generate 4 Roam images and like 3 of them so Liked has multiple cards for density & Shift-click range tests.
    let anchor = null;
    for (let i = 0; i < 4; i++) {
      expect((await page.request.post('/api/roam/ensure', { data: { anchor_id: anchor, demand: true } })).ok()).toBe(true);
      await expect.poll(async () => (await (await page.request.get('/api/artifacts?source=roam')).json()).artifacts.length).toBeGreaterThan(i);
      const list = (await (await page.request.get('/api/artifacts?source=roam')).json()).artifacts;
      anchor = list[0].id;
      await page.request.put('/api/roam/view', { data: { artifact_id: anchor, viewed_at: Date.now() + i } });
      if (i < 3) await page.request.put(`/api/artifacts/${anchor}/feedback`, { data: { value: 1 } });
    }

    await page.goto('/#feed');
    await expect(page.locator('#main-image')).toHaveAttribute('src', /\/api\/artifacts\/.+\/image/);

    // 1. Desktop hides the 56px topbar, moves brand/status into the sidebar, and gives Roam generous height.
    await expect(page.locator('.feed-page > .topbar')).toBeHidden();
    await expect(page.locator('.sidebar-brand')).toBeVisible();
    await expect(page.locator('.sidebar-status-row')).toBeVisible();
    const stageBox = await page.locator('#image-card .image-stage').boundingBox();
    expect(stageBox.height).toBeGreaterThanOrEqual(730);
    await page.screenshot({ path: testInfo.outputPath('desktop-roam.png'), animations: 'disabled' });

    // 2. Desktop Roam keyboard shortcuts: A (anchors), I (info), P (playback), F (immersive), ? (shortcuts dialog).
    await page.keyboard.press('a');
    await expect(page.locator('#image-card .roam-anchors')).toBeVisible();
    await page.keyboard.press('a');
    await expect(page.locator('#image-card .roam-anchors')).toBeHidden();

    await page.keyboard.press('i');
    await expect(page.locator('.image-info-popover')).toBeVisible();
    await page.keyboard.press('i');
    await expect(page.locator('.image-info-popover')).toBeHidden();
    await page.keyboard.press('i');
    await expect(page.locator('.image-info-popover')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('.image-info-popover')).toBeHidden();

    await page.keyboard.press('p');
    await expect(page.locator('#roam-playback')).toHaveAttribute('aria-pressed', 'true');
    await page.keyboard.press('p');
    await expect(page.locator('#roam-playback')).toHaveAttribute('aria-pressed', 'false');

    await page.keyboard.press('f');
    await expect(page.locator('#image-card')).toHaveClass(/immersive/);
    // Opening the anchor panel in immersive mode must not auto-focus the '?' help tip or disable shortcuts.
    const immersiveSrcBefore = await page.locator('#main-image').getAttribute('src');
    await page.keyboard.press('a');
    await expect(page.locator('.roam-anchor-popover')).toBeVisible();
    expect(await page.evaluate(() => document.activeElement?.hasAttribute('data-help') ?? false)).toBe(false);
    await expect(page.locator('#pictide-tooltip')).toHaveCount(0);
    await page.keyboard.press('ArrowLeft');
    await expect(page.locator('#main-image')).not.toHaveAttribute('src', immersiveSrcBefore);
    await page.keyboard.press('ArrowRight');
    await expect(page.locator('#main-image')).toHaveAttribute('src', immersiveSrcBefore);
    // Even after clicking the '?' help button, navigation and panel shortcuts keep working.
    await page.locator('.roam-anchor-popover [data-help]').click();
    await page.keyboard.press('ArrowLeft');
    await expect(page.locator('#main-image')).not.toHaveAttribute('src', immersiveSrcBefore);
    await page.keyboard.press('ArrowRight');
    await expect(page.locator('#main-image')).toHaveAttribute('src', immersiveSrcBefore);
    await page.keyboard.press('a');
    await expect(page.locator('.roam-anchor-popover')).toBeHidden();
    await page.keyboard.press('f');
    await expect(page.locator('#image-card')).not.toHaveClass(/immersive/);

    await page.keyboard.press('?');
    await expect(page.locator('.shortcuts-dialog')).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath('desktop-shortcuts.png'), animations: 'disabled' });
    await page.keyboard.press('Escape');
    await expect(page.locator('.shortcuts-dialog')).toBeHidden();

    // 3. Desktop Generate uses independent scroll panes for Form and Results.
    await page.locator('[data-view=generate]').click();
    await expect(page.locator('#generate-form')).toBeVisible();
    const composeStyles = await page.locator('#compose').evaluate(el => ({
      composeOverflow: getComputedStyle(el).overflowY,
      formOverflow: getComputedStyle(el.querySelector('.generation-form-panel')).overflowY,
      resultsOverflow: getComputedStyle(el.querySelector('.generated-results')).overflowY,
    }));
    expect(composeStyles.composeOverflow).toBe('hidden');
    expect(composeStyles.formOverflow).toBe('auto');
    expect(composeStyles.resultsOverflow).toBe('auto');
    await page.screenshot({ path: testInfo.outputPath('desktop-generate.png'), animations: 'disabled' });

    // 4. Desktop Prompts (>= 1280px) shows Arrange and Preview side-by-side.
    await page.locator('[data-view=prompts]').click();
    await page.getByRole('tab', { name: 'Arrange', exact: true }).click();
    await expect(page.locator('.cooc-settings')).toBeVisible();
    await expect(page.locator('.cooc-preview')).toBeVisible();
    const arrangeBox = await page.locator('.cooc-settings').boundingBox();
    const previewBox = await page.locator('.cooc-preview').boundingBox();
    expect(previewBox.x).toBeGreaterThanOrEqual(arrangeBox.x + arrangeBox.width - 1);
    await page.screenshot({ path: testInfo.outputPath('desktop-prompts-split.png'), animations: 'disabled' });

    // 5. Desktop Liked supports compact grid density toggle (persisted) and Shift-click range selection.
    await page.locator('[data-view=liked]').click();
    await expect(page.locator('#liked-view .generated-card')).toHaveCount(3);
    const grid = page.locator('#liked-view .generated-grid');
    await expect(grid).toHaveAttribute('data-density', 'comfortable');
    await page.locator('.liked-density-toggle').click();
    await expect(grid).toHaveAttribute('data-density', 'compact');
    await page.screenshot({ path: testInfo.outputPath('desktop-liked-compact.png'), animations: 'disabled' });

    // Enable export multi-select and Shift-click from card 0 to card 2 to select all 3.
    await page.getByRole('button', { name: 'Select to export', exact: true }).click();
    const buttons = page.locator('#liked-view .generated-image-button');
    await buttons.nth(0).click();
    await buttons.nth(2).click({ modifiers: ['Shift'] });
    await expect(page.getByText('3 selected')).toBeVisible();
  });
});
