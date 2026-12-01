// Tablet Mode: a wide window gets the wide layout. A phone and a tablet in portrait keep the phone layout.
import { expect, openTile, shot, test } from './fixtures';

const TABLET = { width: 1180, height: 820 }; // an iPad in landscape
const DESKTOP = { width: 1440, height: 900 };
const PORTRAIT = { width: 820, height: 1180 };

test.describe('tablet in landscape', () => {
	test.use({ viewport: TABLET });

	test('Home shows the tiles on the left and the panels in the other room', async ({ page, family }) => {
		await page.goto('/');
		await openTile(page, 'Bottle');
		await page.getByRole('dialog').getByLabel('Amount (ml)').fill('120');
		await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();

		const tiles = page.locator('[data-card="sleep"]');
		const today = page.getByRole('heading', { name: 'Today' });
		await expect(page.getByRole('region', { name: 'Day and night plan' })).toBeVisible();
		await expect(page.getByRole('region', { name: 'The last 7 days' })).toBeVisible();
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
		expect((await tiles.boundingBox())!.x).toBeLessThan((await today.boundingBox())!.x);
		// the bottom bar stays
		await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Home' })).toBeVisible();
		// no part of the page is wider than the window
		expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(TABLET.width);
		await shot(page, 'tablet-1-home', false, 'm20');
	});

	test('the person hides a panel, and the selection stays on this device', async ({ page, family }) => {
		await page.goto('/');
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
		await page.getByRole('button', { name: 'Panels' }).click();
		await page.getByRole('dialog').getByLabel('Assistant').uncheck();
		await shot(page, 'tablet-2-panels', false, 'm20');
		await page.getByRole('dialog').getByRole('button', { name: 'Done' }).click();
		await expect(page.getByRole('region', { name: 'Chat' })).toHaveCount(0);
		await page.reload();
		await expect(page.getByRole('region', { name: 'Day and night plan' })).toBeVisible();
		await expect(page.getByRole('region', { name: 'Chat' })).toHaveCount(0);
	});

	test('the setting forces the phone layout', async ({ page, family }) => {
		await page.goto('/settings/appearance');
		await page.getByRole('button', { name: 'Phone layout' }).click();
		await page.goto('/');
		await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible();
		await expect(page.getByRole('region', { name: 'Chat' })).toHaveCount(0);
		await expect(page.getByRole('button', { name: 'Panels' })).toHaveCount(0);
	});
});

test.describe('tablet in portrait', () => {
	test.use({ viewport: PORTRAIT });

	test('keeps the phone layout', async ({ page, family }) => {
		await page.goto('/');
		await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible();
		await expect(page.getByRole('region', { name: 'Chat' })).toHaveCount(0);
		const main = (await page.locator('main').boundingBox())!;
		expect(main.width).toBeLessThanOrEqual(520);
	});
});

test.describe('desktop', () => {
	test.use({ viewport: DESKTOP });

	test('Home has the wide layout', async ({ page, family }) => {
		await page.goto('/');
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
		expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(DESKTOP.width);
		await shot(page, 'tablet-3-desktop-home', false, 'm20');
	});
});
