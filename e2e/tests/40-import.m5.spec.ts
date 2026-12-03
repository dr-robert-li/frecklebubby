// M5 proof: Huckleberry import through the UI against the built-in fake Huckleberry (HUCKLEBERRY_FAKE=1,
// dev mode only): 2 children (Mia, Leo), 60 rows. Project `m5`.
import type { APIRequestContext, Page } from '@playwright/test';
import { expect, shot, test } from './fixtures';

const snap = (page: Page, name: string, bottom = false) => shot(page, name, bottom, 'm5');

async function entryCount(api: APIRequestContext) {
	const kids: { id: number; name: string }[] = await (await api.get('children')).json();
	let n = 0;
	for (const k of kids) n += (await (await api.get(`children/${k.id}/entries?limit=1000`)).json()).length;
	return { names: kids.map((k) => k.name).sort(), n };
}

async function runImport(page: Page, password: string) {
	await page.getByLabel('Huckleberry email').fill('parent@example.com');
	await page.getByLabel('Huckleberry password').fill(password);
	await page.getByRole('button', { name: 'Sign in to Huckleberry' }).click();
}
const startImport = (page: Page) => page.getByRole('button', { name: 'Start import' }).click();

test('h: one Huckleberry child goes into a child of the family and stays in sync; a clash goes to review', async ({ page, api, family }) => {
	// Leo's one potty entry is 1 hour before the full hour at which the fake account started. The same event is
	// logged here before the import (for this hour and the hour before, because the server can be older).
	const hour = new Date();
	hour.setMinutes(0, 0, 0);
	for (const back of [1, 2]) {
		const r = await api.post(`children/${family.childId}/entries`, { data: { type: 'potty', started_at: new Date(hour.getTime() - back * 3600_000).toISOString(), data: { mode: 'both', result: 'wentPotty' } } });
		expect(r.ok(), await r.text()).toBeTruthy();
	}

	await page.goto('/settings/import');
	await runImport(page, 'any-password');
	await page.getByLabel('Copy Mia to').selectOption('skip');
	await page.getByLabel('Copy Leo to').selectOption({ label: `${family.name} (a child you have now)` });
	await page.getByLabel('Keep Leo in sync').check();
	await page.getByLabel('Sync every').selectOption('6 hours');
	await page.getByLabel('Look back').selectOption('24 hours');
	await snap(page, 'h7-sync-choice', true);
	await startImport(page);
	await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible({ timeout: 60_000 });
	await expect(page.getByRole('heading', { name: 'Keep in sync is on' })).toBeVisible();
	await expect(page.getByLabel('Sync every')).toHaveValue('6');
	expect((await (await api.get('children')).json()).length).toBe(1); // no new child

	const review = page.getByRole('region', { name: 'Entries to review' });
	await expect(review.getByRole('heading', { name: '1 entry needs review' })).toBeVisible();
	await snap(page, 'h8-sync-and-review', true);
	await review.getByRole('button', { name: 'Keep mine' }).click();
	await expect(review).toBeHidden();

	// the Huckleberry entry that stayed out is on a list, and comes back when asked
	await page.getByText('1 Huckleberry entry left out').click();
	await snap(page, 'h9-left-out', true);
	await page.getByRole('button', { name: 'Bring back' }).click();
	await expect(page.getByText('1 Huckleberry entry left out')).toBeHidden();

	await page.getByRole('button', { name: 'Turn off sync' }).click();
	await expect(page.getByRole('heading', { name: 'Keep in sync is on' })).toBeHidden();
	expect((await (await api.get('import/huckleberry/sync')).json()).enabled).toBe(false);

	// A Huckleberry child can be in one family only: free the fake account for the next test.
	expect((await api.delete('family', { data: { confirm: 'Test family' } })).ok()).toBeTruthy();
});

test('h: a parent copies two children from Huckleberry, and a second run makes no copies', async ({ page, api, family }) => {
	// The family already has its own child; rename it so the imported Mia is easy to tell apart.
	await api.patch(`children/${family.childId}`, { data: { name: 'Ada' } });

	await page.goto('/settings/import');
	await runImport(page, 'wrong-password');
	await expect(page.getByText('Huckleberry sign-in failed. Check the email and password.')).toBeVisible({ timeout: 30_000 });
	await snap(page, 'h1-wrong-password', true);

	await page.reload();
	await runImport(page, 'any-password');
	await expect(page.getByRole('heading', { name: 'Where does the data go?' })).toBeVisible({ timeout: 30_000 });
	await snap(page, 'h2-children', true);
	await startImport(page);
	await expect(page.getByLabel('Huckleberry password')).toHaveValue('');
	await snap(page, 'h2-importing', true);
	await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible({ timeout: 60_000 });
	await expect(page.getByText(/^2 children · 60 entries/)).toBeVisible();
	await snap(page, 'h3-done', true);
	const first = await entryCount(api);
	expect(first).toEqual({ names: ['Ada', 'Leo', 'Mia'], n: 60 });

	// the imported children are in the switcher, with their history
	await page.getByRole('button', { name: /^Child: Ada/ }).click();
	await expect(page.getByRole('button', { name: /Mia/ })).toBeVisible();
	await snap(page, 'h4-switcher');
	await page.getByRole('button', { name: /Leo/ }).click();
	await page.getByRole('link', { name: 'Home' }).click();
	await expect(page.getByRole('button', { name: /^Child: Leo/ })).toBeVisible();
	await expect(page.getByText(/ ago$/).first()).toBeVisible();
	await snap(page, 'h5-leo-home');

	// again: no duplicates
	await page.goto('/settings/import');
	await runImport(page, 'any-password');
	await startImport(page);
	await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible({ timeout: 60_000 });
	await snap(page, 'h6-again', true);
	expect(await entryCount(api)).toEqual(first);
});
