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

	test('the person hides a panel in the edit mode, and the selection stays on this device', async ({ page, family }) => {
		await page.goto('/');
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
		const edit = page.getByRole('button', { name: 'Change the panels on Home' });
		await edit.click();
		const bar = page.getByRole('toolbar', { name: 'Change the panels' });
		await page.getByRole('button', { name: 'Hide Assistant' }).click();
		await expect(page.getByRole('region', { name: 'Chat' })).toHaveCount(0);
		await shot(page, 'tablet-2-panels', false, 'm20');
		await bar.getByRole('button', { name: 'Done' }).click();
		await expect(bar).toHaveCount(0);
		await page.reload();
		await expect(page.getByRole('region', { name: 'Day and night plan' })).toBeVisible();
		await expect(page.getByRole('region', { name: 'Chat' })).toHaveCount(0);
		// the edit bar shows the hidden panel again
		await edit.click();
		await bar.getByRole('button', { name: 'Assistant' }).click();
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
	});

	test('the person moves the panels in the edit mode, and the order stays on this device', async ({ page, family }) => {
		await page.goto('/');
		// the Today panel shows when the status of the child is there, so wait for all four
		const order = async () => {
			await expect(page.locator('[data-panel]')).toHaveCount(4);
			return page.locator('[data-panel]').evaluateAll((els) => els.map((e) => e.getAttribute('data-panel')));
		};
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
		expect(await order()).toEqual(['today', 'plan', 'insights', 'chat']);
		// no panel moves out of the edit mode
		await page.locator('[data-panel="chat"]').dragTo(page.locator('[data-panel="today"]'), { sourcePosition: { x: 40, y: 20 }, targetPosition: { x: 40, y: 20 } });
		expect(await order()).toEqual(['today', 'plan', 'insights', 'chat']);
		await page.getByRole('button', { name: 'Change the panels on Home' }).click();
		// the content of a panel is locked in the edit mode
				expect(await page.locator('[data-panel="chat"] .content').evaluate((e) => (e as HTMLElement).inert)).toBe(true);
		// with a drag
		await page.locator('[data-panel="chat"] .mover').dragTo(page.locator('[data-panel="today"] .mover'), { sourcePosition: { x: 40, y: 20 }, targetPosition: { x: 40, y: 20 } });
		expect(await order()).toEqual(['chat', 'today', 'plan', 'insights']);
		await shot(page, 'tablet-3-edit', false, 'm20');
		// with the keyboard
		await page.getByRole('group', { name: /^Assistant\. Move/ }).press('ArrowDown');
		expect(await order()).toEqual(['today', 'chat', 'plan', 'insights']);
		await page.getByRole('toolbar', { name: 'Change the panels' }).getByRole('button', { name: 'Done' }).click();
		await page.reload();
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
		expect(await order()).toEqual(['today', 'chat', 'plan', 'insights']);
		await page.locator('[data-panel="chat"] input').fill('ok'); // out of the edit mode, the content works
	});

	test('History shows the week and one day side by side', async ({ page, family }) => {
		await page.goto('/');
		await openTile(page, 'Bottle');
		await page.getByRole('dialog').getByLabel('Amount (ml)').fill('120');
		await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
		await page.goto('/history');
		await page.getByRole('button', { name: 'Week', exact: true }).click();
		const dayCard = page.getByRole('region', { name: 'The selected day' });
		await expect(dayCard.getByRole('button', { name: /Edit Bottle/ })).toContainText('120 ml');
		// a row of the pattern selects its day; the view stays
		await page.locator('button.day').nth(1).click();
		await expect(page.getByRole('button', { name: 'Week', exact: true })).toHaveAttribute('aria-pressed', 'true');
		await expect(dayCard).toContainText('Nothing logged on this day.');
		expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(TABLET.width);
		await shot(page, 'tablet-4-history', false, 'm20');
	});

	test('Reports, Assistant and Settings use the width', async ({ page, family }) => {
		await page.goto('/reports');
		const charts = page.locator('.charts > section');
		await expect(charts.nth(0)).toContainText('Sleep (hours)'); // the charts, not the cards that show while the page loads
		expect((await charts.nth(0).boundingBox())!.y).toBe((await charts.nth(1).boundingBox())!.y); // two columns
		await shot(page, 'tablet-5-reports', false, 'm20');
		// A made report is long: it has the full width, and it is not next to the short Week and Month controls.
		await page.getByRole('button', { name: 'Make the report' }).click();
		await expect(page.getByRole('button', { name: 'Make a new report' })).toBeVisible({ timeout: 180_000 });
		const [rep, per] = [(await page.locator('.top > .support').boundingBox())!, (await page.locator('.top > .period').boundingBox())!];
		expect(rep.height < 3 * per.height || rep.y + rep.height <= per.y, 'no long report next to the controls').toBe(true);
		await shot(page, 'tablet-5-reports-made', false, 'm20');

		await page.goto('/assistant');
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
		await expect(page.getByRole('tab', { name: 'Ask' })).toHaveCount(0); // the chat is always in view
		await expect(page.getByRole('tab', { name: 'Insights' })).toHaveAttribute('aria-selected', 'true');
		await page.getByRole('tab', { name: 'Sleep plan' }).click();
		await expect(page.getByRole('region', { name: 'Day and night plan' })).toBeVisible();
		await expect(page.getByRole('region', { name: 'Chat' })).toBeVisible();
		expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(TABLET.width);
		await shot(page, 'tablet-6-assistant', false, 'm20');

		await page.goto('/settings');
		const links = page.getByRole('navigation', { name: 'Settings' }).getByRole('link');
		expect((await links.nth(0).boundingBox())!.y).toBe((await links.nth(1).boundingBox())!.y);
		await shot(page, 'tablet-7-settings', false, 'm20');
	});

	test('the setting forces the phone layout', async ({ page, family }) => {
		await page.goto('/settings/appearance');
		await page.getByRole('button', { name: 'Phone layout' }).click();
		await page.goto('/');
		await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible();
		await expect(page.getByRole('region', { name: 'Chat' })).toHaveCount(0);
		await expect(page.getByRole('button', { name: 'Change the panels on Home' })).toHaveCount(0);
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
