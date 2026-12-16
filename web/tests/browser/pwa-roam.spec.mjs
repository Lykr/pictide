import { test, expect } from './fixtures.mjs';

async function enableStandalone(page, context) {
  await context.addInitScript(() => {
    localStorage.setItem('pictide.first-run-guide.v1', JSON.stringify({ version: 1, status: 'dismissed' }));
    Object.defineProperty(navigator, 'standalone', { value: true });
  });
  await page.route(/\/static\/ui\/[^/]+\.css$/, async route => {
    const response = await route.fetch();
    const css = (await response.text())
      .replaceAll('(display-mode:standalone)', '(min-width:0px)')
      .replaceAll('(display-mode:browser)', '(max-width:0px)');
    await route.fulfill({ response, body: css });
  });
}

async function prepareImage(page, width = 900, height = 1600) {
  await page.route(/\/api\/artifacts\/[^/]+\/image$/, route => route.fulfill({
    contentType: 'image/svg+xml',
    body: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#3a5a40"/><stop offset="100%" stop-color="#d4a373"/></linearGradient></defs><rect width="${width}" height="${height}" fill="url(#g)"/></svg>`,
  }));
  await page.request.put('/api/settings/general', { data: { language: 'en', theme: 'light' } });
  await page.request.put('/api/settings/roam', { data: { playback_style: 'single', prefetch_count: 1 } });
  await page.goto('/#feed');
  await expect(page.locator('#empty-generate')).toBeVisible();
  await page.locator('#empty-generate').click();
  await expect(page.locator('#main-image')).toHaveAttribute('src', /\/api\/artifacts\/.+\/image/);
}

test.describe('PWA Roam full-bleed glass UI', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('image stage fills the full viewport behind translucent glass chrome and toggles on tap without layout shift', async ({ page, context }, testInfo) => {
    await enableStandalone(page, context);
    await prepareImage(page);
    await page.evaluate(() => {
      document.documentElement.style.setProperty('--safe-area-top', '59px');
      document.documentElement.style.setProperty('--safe-area-bottom', '34px');
    });

    const stage = page.locator('#image-card .image-stage');
    const stageBox = await stage.boundingBox();
    expect(stageBox.x).toBe(0);
    expect(stageBox.y).toBe(0);
    expect(stageBox.width).toBe(390);
    expect(stageBox.height).toBe(844);

    // Floating chrome uses translucent glass surfaces inside the safe area without an upper-left page title pill.
    const options = page.locator('#roam-options-controls');
    const toolbar = page.locator('#image-card > [data-image-toolbar]');
    const nav = page.locator('nav.sidebar');
    const titleBox = await page.locator('#view-title').boundingBox();
    expect(titleBox.width).toBeLessThanOrEqual(1);
    await expect(page.locator('#roam-immersive')).toBeHidden();
    const styles = await Promise.all([
      options.evaluate(el => ({ filter: getComputedStyle(el).backdropFilter, bg: getComputedStyle(el).backgroundColor })),
      toolbar.evaluate(el => ({ filter: getComputedStyle(el).backdropFilter, bg: getComputedStyle(el).backgroundColor })),
      nav.evaluate(el => ({ filter: getComputedStyle(el).backdropFilter, bg: getComputedStyle(el).backgroundColor })),
    ]);
    for (const style of styles) {
      expect(style.filter).toContain('blur(');
      expect(style.bg).not.toBe('rgb(255, 255, 255)');
    }
    const optionsBox = await options.boundingBox();
    const toolbarBox = await toolbar.boundingBox();
    const navBox = await nav.boundingBox();
    expect(optionsBox.y).toBeGreaterThanOrEqual(59);
    expect(navBox.y + navBox.height).toBeLessThanOrEqual(844 - 34 + 1);
    expect(toolbarBox.y + toolbarBox.height).toBeLessThanOrEqual(navBox.y);
    await page.screenshot({ path: testInfo.outputPath('pwa-roam-glass-visible.png'), animations: 'disabled' });

    // Short tap on the image hides floating chrome without shifting the image stage.
    await stage.tap();
    await expect(page.locator('.feed-page')).toHaveClass(/pwa-chrome-hidden/);
    expect(await stage.boundingBox()).toEqual(stageBox);
    await page.screenshot({ path: testInfo.outputPath('pwa-roam-glass-hidden.png'), animations: 'disabled' });

    // Tapping again restores floating chrome.
    await stage.tap();
    await expect(page.locator('.feed-page')).not.toHaveClass(/pwa-chrome-hidden/);

    // Opening anchors keeps the full-bleed stage unshrunk and holds chrome visible.
    await page.locator('.roam-anchor-trigger').click();
    const anchorPanel = page.locator('#image-card .roam-anchors');
    await expect(anchorPanel).toBeVisible();
    expect(await stage.boundingBox()).toEqual(stageBox);
    await page.screenshot({ path: testInfo.outputPath('pwa-roam-glass-anchors.png'), animations: 'disabled' });

    // Focusing the add-anchor input while the software keyboard shrinks a portrait PWA viewport
    // must keep the panel full-width and roomy rather than squashing it into the landscape side rail.
    await page.locator('.roam-anchor-add').getByRole('button', { name: 'Add anchor', exact: true }).click();
    const anchorInput = page.getByRole('combobox', { name: 'Add anchor', exact: true });
    await expect(anchorInput).toBeVisible();
    await page.setViewportSize({ width: 390, height: 420 });
    await page.evaluate(() => document.documentElement.style.setProperty('--safe-area-bottom', '0px'));
    const keyboardPanelBox = await anchorPanel.boundingBox();
    expect(keyboardPanelBox.width).toBeGreaterThanOrEqual(340);
    expect(keyboardPanelBox.height).toBeGreaterThanOrEqual(120);
    expect(keyboardPanelBox.y).toBeGreaterThanOrEqual(59);
    expect(keyboardPanelBox.y + keyboardPanelBox.height).toBeLessThanOrEqual(420);
    await expect(anchorInput).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath('pwa-roam-anchors-keyboard.png'), animations: 'disabled' });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.evaluate(() => document.documentElement.style.setProperty('--safe-area-bottom', '34px'));
    await page.locator('.roam-anchor-trigger').click();

    // Navigating to another section keeps the floating glass nav and clears roam chrome-hidden state.
    await page.locator('nav.sidebar [data-view=settings]').click();
    await expect(page.locator('#settings-view')).toBeVisible();
    await expect(page.locator('.feed-page')).not.toHaveClass(/pwa-chrome-hidden/);
  });

  test('Liked, GeneratedViewer, Generate, Prompts, and Settings use cohesive Liquid Glass chrome in standalone PWA', async ({ page, context }, testInfo) => {
    await enableStandalone(page, context);
    await prepareImage(page);
    await page.evaluate(() => {
      document.documentElement.style.setProperty('--safe-area-top', '59px');
      document.documentElement.style.setProperty('--safe-area-bottom', '34px');
    });

    // Like the image so Liked has content and can open full-bleed GeneratedViewer.
    const image = await page.locator('#main-image').getAttribute('src');
    await page.request.put(image.replace(/\/image$/, '/feedback'), { data: { value: 1 } });

    // Liked view: single-row top filter + glass action capsule + 3-column mobile photo grid.
    await page.locator('nav.sidebar [data-view=liked]').click();
    await expect(page.locator('#liked-view .generated-card')).toHaveCount(1);
    expect(parseFloat(await page.locator('#liked-view').evaluate(el => getComputedStyle(el).paddingTop))).toBeLessThanOrEqual(64);
    expect(await page.locator('#liked-view .generated-grid').evaluate(el => getComputedStyle(el).gridTemplateColumns.split(' ').length)).toBe(3);
    const likedTagsBox = await page.locator('#liked-view .liked-filter-bar > button').first().boundingBox();
    const likedSortBox = await page.locator('#liked-view .liked-filter-bar [data-slot=select-trigger]').boundingBox();
    expect(Math.abs(likedTagsBox.y - likedSortBox.y)).toBeLessThanOrEqual(4);
    expect(await page.locator('#liked-privacy-controls').evaluate(el => getComputedStyle(el).backdropFilter)).toContain('blur(');
    await page.screenshot({ path: testInfo.outputPath('pwa-liked-glass.png'), animations: 'disabled' });

    // Opening GeneratedViewer expands full-bleed edge-to-edge with floating glass pills and tap-to-hide.
    await page.locator('#liked-view .generated-card').first().click();
    const viewer = page.locator('.generated-viewer');
    await expect(viewer).toBeVisible();
    const viewerStage = viewer.locator('.generated-viewer-stage');
    await expect.poll(() => viewerStage.boundingBox()).toEqual({ x: 0, y: 0, width: 390, height: 844 });
    await expect(viewer.locator('.generated-viewer-immersive')).toBeHidden();
    expect(await viewer.locator('.generated-viewer-heading').evaluate(el => getComputedStyle(el).backdropFilter)).toContain('blur(');
    await page.screenshot({ path: testInfo.outputPath('pwa-viewer-glass.png'), animations: 'disabled' });
    await viewerStage.tap();
    await expect(viewer).toHaveClass(/pwa-chrome-hidden/);
    await viewerStage.tap();
    await expect(viewer).not.toHaveClass(/pwa-chrome-hidden/);
    await viewer.getByRole('button', { name: 'Close image', exact: true }).click();
    await expect(viewer).toBeHidden();

    // Prompts view: tabs start flush at top safe area and status dot sits inline without squeezing selector.
    await page.locator('nav.sidebar [data-view=prompts]').click();
    await expect(page.locator('#prompts-view')).toBeVisible();
    expect((await page.locator('#prompts-view .editor-toolbar').boundingBox()).width).toBeLessThanOrEqual(1);
    await expect(page.locator('#prompts-view .pwa-library-status')).toBeVisible();
    expect((await page.locator('#prompts-view .editor-tabs [data-slot=tabs-list]').boundingBox()).y).toBeLessThanOrEqual(72);
    expect((await page.locator('#prompts-view .cooc-library-selection [data-slot=select-trigger]').boundingBox()).width).toBeGreaterThanOrEqual(120);
    await page.screenshot({ path: testInfo.outputPath('pwa-prompts-glass.png'), animations: 'disabled' });

    // Settings view: sticky glass tab bar at top safe area without overlapping content + scroll hides bottom nav.
    await page.locator('nav.sidebar [data-view=settings]').click();
    await expect(page.locator('#settings-view')).toBeVisible();
    const settingsTabsBox = await page.locator('#settings-view > [data-slot=tabs]').boundingBox();
    const settingsCardBox = await page.locator('#settings-general').boundingBox();
    expect(settingsTabsBox.y).toBeGreaterThanOrEqual(59);
    expect(settingsTabsBox.y).toBeLessThanOrEqual(72);
    expect(settingsCardBox.y).toBeGreaterThanOrEqual(settingsTabsBox.y + settingsTabsBox.height - 1);
    expect(await page.locator('.settings-navigation').evaluate(el => getComputedStyle(el).backdropFilter)).toContain('blur(');
    expect(await page.locator('#settings-view > [data-slot=tabs]').evaluate(el => getComputedStyle(el).position)).toBe('sticky');
    await page.screenshot({ path: testInfo.outputPath('pwa-settings-glass.png'), animations: 'disabled' });
    // Switch to Roam settings (taller form) to verify downward scroll hides bottom nav and upward scroll restores it.
    await page.locator('[data-settings-section=roam]').click();
    await expect(page.locator('#settings-roam')).toBeVisible();
    await page.locator('#settings-view').evaluate(el => {
      el.scrollTop = 10; el.dispatchEvent(new Event('scroll'));
      el.scrollTop = 120; el.dispatchEvent(new Event('scroll'));
    });
    await expect(page.locator('.feed-page')).toHaveClass(/pwa-scroll-nav-hidden/);
    await page.locator('#settings-view').evaluate(el => {
      el.scrollTop = 40; el.dispatchEvent(new Event('scroll'));
    });
    await expect(page.locator('.feed-page')).not.toHaveClass(/pwa-scroll-nav-hidden/);

    // Generate view: mobile segmented switch (Generate | Results) cleanly above form without overlap.
    await page.locator('nav.sidebar [data-view=generate]').click();
    await expect(page.locator('#compose')).toBeVisible();
    await expect(page.locator('#compose .pwa-compose-tabs')).toBeVisible();
    const composeTabsBox = await page.locator('#compose .pwa-compose-tabs').boundingBox();
    const composeFormBox = await page.locator('#compose .generation-form-panel').boundingBox();
    expect(composeTabsBox.y).toBeGreaterThanOrEqual(59);
    expect(composeTabsBox.y).toBeLessThanOrEqual(72);
    expect(composeFormBox.y).toBeGreaterThanOrEqual(composeTabsBox.y + composeTabsBox.height - 1);
    await expect(page.locator('#compose .generated-results')).toBeHidden();
    await page.screenshot({ path: testInfo.outputPath('pwa-generate-glass.png'), animations: 'disabled' });
    await page.locator('#compose .pwa-compose-tabs').getByRole('tab', { name: 'Results', exact: true }).click();
    await expect(page.locator('#compose .generated-results')).toBeVisible();
    await expect(page.locator('#compose .generation-form-panel')).toBeHidden();
    await page.locator('#compose .pwa-compose-tabs').getByRole('tab', { name: 'Generate', exact: true }).click();
    await expect(page.locator('#compose .generation-form-panel')).toBeVisible();
  });

  test('landscape PWA Roam keeps full-bleed stage and non-overlapping floating controls in dark mode', async ({ page, context }, testInfo) => {
    await page.setViewportSize({ width: 844, height: 390 });
    await enableStandalone(page, context);
    await prepareImage(page, 1600, 900);
    await page.request.put('/api/settings/general', { data: { language: 'en', theme: 'dark' } });
    await page.reload();
    await expect(page.locator('#main-image')).toHaveAttribute('src', /\/api\/artifacts\/.+\/image/);
    const stageBox = await page.locator('#image-card .image-stage').boundingBox();
    expect(stageBox.width).toBe(844);
    expect(stageBox.height).toBe(390);
    const toolbarBox = await page.locator('#image-card > [data-image-toolbar]').boundingBox();
    const navBox = await page.locator('nav.sidebar').boundingBox();
    expect(toolbarBox.y + toolbarBox.height).toBeLessThanOrEqual(navBox.y);
    await page.screenshot({ path: testInfo.outputPath('pwa-roam-landscape-dark.png'), animations: 'disabled' });
  });
});
