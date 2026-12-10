import { test, expect } from './fixtures';

test.describe.configure({ timeout: 90_000 });

test('auditor reviews a vendor, records a control test and opens an investigation', async ({ page, signInAs }) => {
  await signInAs('Auditor');
  await page.goto('/vendors');
  await page.getByRole('table', { name: 'Vendors' }).getByRole('link').first().click();
  await expect(page.getByRole('heading', { name: 'Bank-change timeline' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Monthly activity' })).toBeVisible();

  await page.goto('/controls');
  await page.getByRole('table', { name: 'Risk and control matrix' }).getByRole('link', { name: 'Goods receipt before payment' }).click();
  await page.getByLabel('Design adequacy').selectOption('effective');
  await page.getByLabel('Operating effectiveness').selectOption('insufficient_evidence');
  await page.getByLabel('Test date').fill('2025-12-01');
  await page.getByLabel('Test procedure').fill('Compare recorded receipts with the paid invoices.');
  await page.getByRole('button', { name: 'Record test' }).click();
  await expect(page.getByText('Design: Adequate · Operating: Insufficient evidence').first()).toBeVisible();

  await page.goto('/investigations');
  await page.getByRole('link', { name: 'Open case' }).click();
  const title = `Evidence check ${Date.now()}`;
  // Exact match: the list page's "Case title or reference" filter would otherwise match before navigation finishes.
  await expect(page.getByRole('heading', { level: 1, name: 'Open case' })).toBeVisible();
  await page.getByLabel('Case title', { exact: true }).fill(title);
  await page.getByRole('button', { name: 'Open case' }).click();
  await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible();
  await page.getByLabel('Next status').selectOption('under_review');
  await page.getByRole('button', { name: 'Update status' }).click();
  await expect(page.getByText('Open → Under review')).toBeVisible();
  await page.getByLabel('New comment').fill('Supplier proof reviewed.');
  await page.getByRole('button', { name: 'Post comment' }).click();
  await expect(page.getByRole('region', { name: 'Comments' }).getByText('Supplier proof reviewed.')).toBeVisible();
});

test('owner submits evidence and assigned reviewer closes the action', async ({ page, signInAs }) => {
  await signInAs('Auditor');
  await page.goto('/remediation/new');
  const title = `Confirm matching control ${Date.now()}`;
  const nextWeek = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  await page.getByLabel('Action title').fill(title);
  await page.getByLabel('Business owner').selectOption({ index: 1 });
  await page.getByLabel('Due date').fill(nextWeek);
  await page.getByRole('button', { name: 'Assign action' }).click();
  await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible();
  const actionUrl = page.url();

  await page.context().clearCookies();
  await signInAs('Business Owner');
  await page.goto(actionUrl);
  await page.getByLabel('Work completed').fill('Three sample invoices matched to their receipts.');
  await page.getByRole('button', { name: 'Submit evidence' }).click();
  await expect(page.getByText('Evidence submitted', { exact: true })).toBeVisible();

  await page.context().clearCookies();
  await signInAs('Auditor');
  await page.goto(actionUrl);
  await page.getByRole('region', { name: 'Next step' }).getByRole('combobox').selectOption('close');
  await page.getByLabel('Review comment').fill('Verified all three samples.');
  await page.getByRole('button', { name: 'Record decision' }).click();
  await expect(page.getByText('Verified all three samples.')).toBeVisible();
});

test('admin can access rule settings and export the Excel register', async ({ page, signInAs }) => {
  await signInAs('Admin');
  await page.goto('/settings');
  await expect(page.getByRole('heading', { name: 'Rule settings' })).toBeVisible();
  await page.getByText('Unusual vendor payment', { exact: true }).click();
  await expect(page.getByLabel('minimum amount')).toHaveValue('500000');

  await page.goto('/reports');
  await page.getByLabel('Engagement', { exact: true }).selectOption({ label: 'FY2025-26 Procure-to-pay review (demo)' });
  await page.getByLabel('File format').selectOption('xlsx');
  await page.getByRole('button', { name: 'Generate XLSX' }).click();
  const link = page.getByRole('link', { name: 'Download XLSX' });
  await expect(link).toBeVisible();
  const download = page.waitForEvent('download');
  await link.click();
  expect((await download).suggestedFilename()).toMatch(/\.xlsx$/);
});
