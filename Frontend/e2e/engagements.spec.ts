import { test, expect } from './fixtures';

test('Admin creates an engagement, moves it a stage and finds both changes in the audit log', async ({ page, signInAs }) => {
  const name = `E2E P2P review ${Date.now()}`;
  await signInAs('Admin');

  await page.goto('/engagements');
  await page.getByRole('link', { name: 'New engagement' }).click();
  await expect(page.getByRole('heading', { name: 'New engagement' })).toBeVisible();

  await page.getByLabel('Engagement name').fill(name);
  await page.getByLabel('Department').selectOption({ label: 'Procurement' });
  await page.getByLabel('Period start').fill('2025-04-01');
  await page.getByLabel('Period end').fill('2026-03-31');
  await page.getByLabel('Objectives').fill('Check duplicate vendor payments.');
  await page.getByLabel('Applicable policy versions').fill('P2P Policy v3.2');
  await page.getByRole('checkbox', { name: /Auditor Test|Auditor Demo/ }).check();
  await page.getByRole('button', { name: 'Create engagement' }).click();

  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible();
  const lifecycle = page.getByRole('list', { name: 'Engagement lifecycle' });
  await expect(lifecycle.locator('[aria-current="step"]')).toContainText('Planning');

  await page.getByLabel('Note for the audit log (optional)').fill('Ledgers requested from Finance.');
  await page.getByRole('button', { name: 'Move to data collection' }).click();
  await expect(lifecycle.locator('[aria-current="step"]')).toContainText('Data collection');

  await page.goto('/audit-logs');
  await page.getByLabel('Search the log').fill(name);
  await page.getByRole('button', { name: 'Search', exact: true }).click();

  const log = page.getByRole('table', { name: 'Audit log' });
  const rows = log.locator(':scope > tbody > tr');
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText('Stage changed');
  await expect(rows.nth(1)).toContainText('Created');
  await expect(rows.nth(1)).toContainText('admin@audit-copilot.test');

  await rows.nth(0).getByText('Show 1 field').click();
  await expect(rows.nth(0).getByRole('table', { name: 'Changed fields' })).toContainText('Data collection');
  await expect(rows.nth(0)).toContainText('Ledgers requested from Finance.');
});

test('Auditor can open engagements but not the audit log', async ({ page, signInAs }) => {
  await signInAs('Auditor');
  await page.goto('/engagements');
  await expect(page.getByRole('heading', { name: 'Engagements' })).toBeVisible();
  await page.goto('/audit-logs');
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible();
});
