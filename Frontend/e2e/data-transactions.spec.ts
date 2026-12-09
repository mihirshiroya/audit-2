import { test, expect } from './fixtures';
import { uploadFixture } from './helpers';

test('Auditor uploads the 500-row fixture, sees the profile, then browses transactions', async ({ page, signInAs }) => {
  const name = `E2E P2P fixture ${Date.now()}`;
  await signInAs('Auditor');
  await uploadFixture(page, name);

  const profile = page.getByRole('region', { name: 'Quality profile' });
  await expect(profile.getByText('Structural checks passed')).toBeVisible();
  await expect(profile.getByRole('table', { name: 'Rows by file' }).getByRole('row', { name: /transactions\.csv/ })).toContainText('500');
  await expect(page.getByRole('list', { name: `${name} versions` })).toContainText('Loaded');

  await page.getByRole('link', { name: 'Browse transactions' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Transactions' })).toBeVisible();
  const table = page.getByRole('table', { name: 'Transactions' });
  await expect(page.getByRole('navigation', { name: 'Transactions pagination' })).toContainText('of 500');

  await page.getByLabel('Min amount (₹)').fill('100000');
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page).toHaveURL(/amountMin=100000/);
  await expect(page.getByRole('navigation', { name: 'Transactions pagination' })).not.toContainText('of 500');

  await table.locator('tbody tr').first().getByRole('button').click();
  const sheet = page.getByRole('dialog');
  await expect(sheet).toBeVisible();
  await expect(sheet.getByRole('region', { name: 'Vendor' })).toContainText('Bank account history');
  await expect(sheet.getByRole('region', { name: 'Payment' })).toBeVisible();
  await expect(sheet.getByRole('region', { name: 'Invoice' })).toBeVisible();
  await sheet.getByRole('button', { name: 'Close' }).click();
  await expect(sheet).toBeHidden();
});

test('Business Owner cannot open data sources or transactions', async ({ page, signInAs }) => {
  await signInAs('Business Owner');
  await page.goto('/data');
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible();
  await page.goto('/transactions');
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible();
});
