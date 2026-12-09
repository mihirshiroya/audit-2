import { test, expect } from './fixtures';
import { uploadFixture } from './helpers';

test('Auditor uploads data, runs detection and opens an R-001 duplicate payment finding', async ({ page, signInAs }) => {
  const stamp = Date.now();
  await signInAs('Auditor');
  await uploadFixture(page, `E2E findings fixture ${stamp}`);

  await page.goto('/engagements/new');
  await page.getByLabel('Engagement name').fill(`E2E detection run ${stamp}`);
  await page.getByLabel('Department').selectOption({ label: 'Procurement' });
  await page.getByLabel('Period start').fill('2025-04-01');
  await page.getByLabel('Period end').fill('2026-03-31');
  await page.getByRole('button', { name: 'Create engagement' }).click();
  await expect(page.getByRole('heading', { name: 'Run history' })).toBeVisible();

  await page.getByRole('button', { name: 'Run detection' }).click();
  const history = page.getByRole('list', { name: 'Run history' });
  await expect(history.getByRole('listitem').first()).toContainText('completed', { timeout: 60_000 });

  await history.getByRole('link', { name: 'View findings' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Findings' })).toBeVisible();
  await page.getByLabel('Rule').selectOption('R-001');
  await expect(page).toHaveURL(/rule=R-001/);

  const table = page.getByRole('table', { name: 'Findings' });
  await expect(table.locator('tbody tr')).toHaveCount(1);
  await table.locator('tbody tr').first().getByRole('link').click();

  await expect(page.getByRole('heading', { name: 'What the rule found' })).toBeVisible();
  await expect(page.getByText('R-001 · version')).toBeVisible();
  const evidence = page.getByRole('table', { name: 'Evidence' });
  await expect(evidence).toContainText('Duplicate payment');
  await expect(evidence).toContainText('Original payment');

  await evidence.getByRole('button', { name: /^TXN-/ }).first().click();
  await expect(page.getByRole('dialog').getByRole('region', { name: 'Invoice' })).toBeVisible();
  await page.getByRole('dialog').getByRole('button', { name: 'Close' }).click();

  await page.getByText('Under review', { exact: true }).last().click();
  await page.getByLabel('Working note').fill('Checking with AP whether the second payment was recovered.');
  await page.getByRole('button', { name: 'Save review' }).click();
  await expect(page.getByText(/Last updated by/)).toBeVisible();

  await page.goto('/dashboard');
  await expect(page.getByRole('heading', { name: 'Audit analytics' })).toBeVisible();
  await expect(page.getByText('Potential exposure')).toBeVisible();
});

test('Business Owner cannot open findings', async ({ page, signInAs }) => {
  await signInAs('Business Owner');
  await page.goto('/findings');
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible();
});
