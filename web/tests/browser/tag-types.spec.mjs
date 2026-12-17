import { test, expect } from './fixtures.mjs';

test.describe('Tag types editor and grouped Roam anchors', () => {
  test('manage custom tag types in Prompts and group/pin types in Roam desktop and mobile', async ({ page, context }, testInfo) => {
    await page.setViewportSize({ width: 1365, height: 900 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await context.addInitScript(() => localStorage.setItem('pictide.first-run-guide.v1', JSON.stringify({ version: 1, status: 'dismissed' })));
    await page.request.put('/api/settings/general', { data: { language: 'en', theme: 'light' } });

    // Seed two custom tag types via API + verify Prompts -> Tag types UI CRUD.
    await page.goto('/#prompts');
    const typesTab = page.getByRole('tab', { name: 'Tag types' });
    await expect(typesTab).toBeVisible();
    await typesTab.click();

    await page.getByLabel('Type name').fill('Lighting');
    const tagInput = page.getByRole('combobox', { name: 'Add tag to type', exact: true });
    await tagInput.fill('sunlight');
    await tagInput.press('Enter');
    await tagInput.fill('quiet evening light');
    await tagInput.press('Enter');
    await page.getByRole('button', { name: 'Save', exact: true }).click();
    await expect(page.locator('.cooc-type-chip', { hasText: 'Lighting' })).toBeVisible();

    // Create a second custom type via UI to verify multi-group visual layout.
    await page.getByRole('button', { name: 'New type' }).click();
    await page.getByLabel('Type name').fill('Nature');
    await tagInput.fill('garden');
    await tagInput.press('Enter');
    await tagInput.fill('blue sky');
    await tagInput.press('Enter');
    await tagInput.fill('flowers');
    await tagInput.press('Enter');
    await page.getByRole('button', { name: 'Save', exact: true }).click();
    await expect(page.locator('.cooc-type-chip', { hasText: 'Nature' })).toBeVisible();

    await page.screenshot({ path: testInfo.outputPath('prompts-tag-types-desktop.png'), animations: 'disabled' });

    // Prepare a Roam image whose tags fall into Lighting, Nature, and Other.
    await page.route('**/api/artifacts/*/image', route => route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="832" height="1216"><defs><linearGradient id="g" x2="1" y2="1"><stop stop-color="#c3d0c5"/><stop offset="1" stop-color="#606d88"/></linearGradient></defs><rect width="100%" height="100%" fill="url(#g)"/></svg>',
    }));
    const tags = ['illustration', 'garden', 'blue sky', 'sunlight', 'quiet evening light', 'flowers', 'warm colors'];
    await page.request.post('/api/jobs', {
      data: { request_id: 'tag-types-roam', backend_id: 'fixture', positive: tags.join(', '), negative: '', seed: 1 },
    });
    await expect.poll(async () => (await (await page.request.get('/api/artifacts')).json()).total).toBe(1);
    const image = (await (await page.request.get('/api/artifacts')).json()).artifacts[0];
    await page.request.put(`/api/artifacts/${image.id}/feedback`, { data: { value: 1 } });
    await page.request.post('/api/roam/start', { data: { artifact_id: image.id } });
    await page.request.put('/api/settings/roam', { data: { pinned_positive: [], excluded_positive: [], pinned_types: [] } });

    // Also add a third custom type whose tags are NOT on the current image so we can pin it via search.
    await page.request.post('/api/candidate/tag-types', {
      data: { name: 'Weather', tags: ['rain', 'snow', 'fog'] },
    });

    await page.goto('/#feed');
    await expect(page.locator('#main-image')).toHaveAttribute('src', `/api/artifacts/${image.id}/image`);
    await page.locator('.roam-anchor-trigger').click();
    const panel = page.locator('.roam-anchors:visible');
    await expect(panel).toBeVisible();

    // Verify block list appears sorted by type name first, then tag name.
    await expect(panel.locator('.roam-anchor-terms')).toHaveAttribute('data-grouped', 'true');
    const lightingHead = panel.locator('.roam-anchor-group-head', { hasText: 'Lighting' });
    const natureHead = panel.locator('.roam-anchor-group-head', { hasText: 'Nature' });
    await expect(lightingHead).toBeVisible();
    await expect(natureHead).toBeVisible();
    await expect(panel.locator('.roam-anchor-group-label', { hasText: 'Other' })).toBeVisible();
    const order = await panel.locator('.roam-anchor-group').evaluateAll(groups =>
      groups.map(group => ({
        title: (group.querySelector('.roam-anchor-group-head, .roam-anchor-group-label')?.textContent ?? '').trim(),
        tags: [...group.querySelectorAll('.roam-anchor-term')].map(chip => chip.textContent?.trim()),
      })),
    );
    expect(order).toEqual([
      { title: 'Lighting', tags: ['quiet evening light', 'sunlight'] },
      { title: 'Nature', tags: ['blue sky', 'flowers', 'garden'] },
      { title: 'Other', tags: ['illustration', 'warm colors'] },
    ]);

    // Click Lighting group header to pin the Lighting type.
    await lightingHead.click();
    await expect(lightingHead).toHaveAttribute('aria-pressed', 'true');
    await expect(lightingHead).toHaveAttribute('data-pinned', 'true');
    await expect(page.locator('.roam-anchor-count')).toHaveText('1');

    // Pin standalone "Weather" type from add-anchor autocomplete.
    const addInput = panel.getByRole('combobox', { name: 'Add anchor', exact: true });
    await addInput.click();
    await addInput.fill('weather');
    const weatherOption = page.locator('.roam-anchor-suggestions [data-slot="command-item"][data-value^="type:"]', { hasText: 'Weather' });
    await expect(weatherOption).toBeVisible();
    await weatherOption.click();
    await expect(panel.locator('.roam-anchor-type-pill', { hasText: 'Weather' })).toBeVisible();
    await expect(page.locator('.roam-anchor-count')).toHaveText('2');

    await page.screenshot({ path: testInfo.outputPath('roam-grouped-anchors-desktop.png'), animations: 'disabled' });

    // Hide type view -> switches to flat chips while keeping active pinned type pills visible.
    await panel.getByRole('button', { name: 'Hide type view' }).click();
    await expect(panel.locator('.roam-anchor-terms')).not.toHaveAttribute('data-grouped', 'true');
    await expect(panel.locator('.roam-anchor-group')).toHaveCount(0);
    await expect(panel.locator('.roam-anchor-type-pill')).toHaveCount(2);
    await page.screenshot({ path: testInfo.outputPath('roam-flat-anchors-desktop.png'), animations: 'disabled' });

    // Show type view again -> restores block list.
    await panel.getByRole('button', { name: 'Show type view' }).click();
    await expect(panel.locator('.roam-anchor-terms')).toHaveAttribute('data-grouped', 'true');
    await expect(panel.locator('.roam-anchor-group')).toHaveCount(3);

    // Verify mobile viewport (390px) has no horizontal overflow on Roam anchors and Prompts tabs.
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(panel).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath('roam-grouped-anchors-mobile.png'), animations: 'disabled' });

    await page.goto('/#prompts');
    await page.getByRole('tab', { name: 'Tag types' }).click();
    await expect(page.locator('.cooc-type-chip', { hasText: 'Weather' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath('prompts-tag-types-mobile.png'), animations: 'disabled' });

    // Delete "Weather" custom type from UI and verify it disappears and gets pruned from pinned_types.
    await page.locator('.cooc-type-chip', { hasText: 'Weather' }).click();
    await page.getByRole('button', { name: 'Delete tag type' }).click();
    await page.getByRole('button', { name: 'Confirm', exact: true }).click();
    await expect(page.locator('.cooc-type-chip', { hasText: 'Weather' })).toHaveCount(0);
    const roamAfter = await (await page.request.get('/api/settings/roam')).json();
    expect(roamAfter.pinned_types.length).toBe(1);
  });
});
