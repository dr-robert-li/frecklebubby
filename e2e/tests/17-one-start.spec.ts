import { expect, test } from './fixtures';

// The start code ran two times on each load. With Clerk sign-in that made two Clerk instances, and the page
// loaded again each 45 seconds (0.11.1).
test('the app starts one time on a page load, and the page is not kept by the browser', async ({ page, family }) => {
	expect(family.childId).toBeTruthy();
	let starts = 0;
	page.on('request', (r) => {
		if (new URL(r.url()).pathname === '/api/v1/config') starts++;
	});
	const res = await page.goto('/');
	expect(res!.headers()['cache-control']).toBe('no-cache');
	await expect(page.getByRole('link', { name: 'Home' })).toBeVisible();
	await page.waitForTimeout(1500);
	expect(starts).toBe(1);
});
