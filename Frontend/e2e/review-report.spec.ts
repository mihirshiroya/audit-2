import { test, expect } from './fixtures';
import { uploadFixture } from './helpers';

/**
 * The PRD §21 "two-minute demo": upload → run → investigate a duplicate payment → verify the policy →
 * approve the exception → export the report. Gemini stays disabled here; the citation falls back to the
 * rule's mapped clause.
 */
test('two-minute demo: Auditor submits, Risk Manager approves, report is exported', async ({ page, signInAs }) => {
  test.setTimeout(180_000);
  const stamp = Date.now();
  const engagementName = `E2E demo ${stamp}`;

  await signInAs('Auditor');
  await uploadFixture(page, `E2E demo fixture ${stamp}`);

  await page.goto('/engagements/new');
  await page.getByLabel('Engagement name').fill(engagementName);
  await page.getByLabel('Department').selectOption({ label: 'Procurement' });
  await page.getByLabel('Period start').fill('2025-04-01');
  await page.getByLabel('Period end').fill('2026-03-31');
  await page.getByRole('button', { name: 'Create engagement' }).click();
  await page.getByRole('button', { name: 'Run detection' }).click();
  const history = page.getByRole('list', { name: 'Run history' });
  await expect(history.getByRole('listitem').first()).toContainText('completed', { timeout: 60_000 });

  await history.getByRole('link', { name: 'View findings' }).click();
  await page.getByLabel('Rule').selectOption('R-001');
  const table = page.getByRole('table', { name: 'Findings' });
  await expect(table.locator('tbody tr')).toHaveCount(1);
  await table.locator('tbody tr').first().getByRole('link').click();
  const findingUrl = page.url();

  await expect(page.getByRole('table', { name: 'Evidence' })).toContainText('Duplicate payment');
  await expect(page.getByRole('heading', { name: 'Review history' })).toBeVisible();

  const approval = page.getByRole('region', { name: 'Approval' });
  await approval.getByLabel('Confirmed exception').check();
  await approval.getByLabel('Basis for the conclusion').fill('Same invoice paid twice; no reversal or recovery on file.');
  await approval.getByRole('button', { name: 'Submit for approval' }).click();
  await expect(page.getByText('Awaiting approval').first()).toBeVisible();
  const timeline = page.getByRole('list', { name: 'Review history' });
  await expect(timeline.getByRole('listitem')).toHaveCount(1);
  await expect(timeline).toContainText('Submitted for approval');
  await expect(approval.getByRole('button', { name: 'Approve' })).toHaveCount(0);

  await page.context().clearCookies();
  await signInAs('Risk Manager');
  await page.goto(findingUrl);
  await expect(approval).toContainText('proposes');
  await approval.getByLabel('Decision comment').fill('Agreed. Raise recovery with the vendor.');
  await approval.getByRole('button', { name: 'Approve' }).click();
  await expect(timeline.getByRole('listitem')).toHaveCount(2);
  await expect(timeline).toContainText('Approved');
  await expect(page.getByText('Confirmed exception').first()).toBeVisible();

  await page.goto('/reports');
  await expect(page.getByRole('heading', { level: 1, name: 'Reports' })).toBeVisible();
  await page.getByLabel('Engagement', { exact: true }).selectOption({ label: engagementName });
  await page.getByRole('button', { name: 'Generate PDF' }).click();
  const reports = page.getByRole('list', { name: 'Generated reports' });
  await expect(reports.getByRole('listitem').first()).toContainText(engagementName, { timeout: 30_000 });
  await expect(page.getByRole('region', { name: /audit report/ })).toContainText('Approved exceptions');
  await expect(page.locator('iframe[title^="Preview of"]')).toBeVisible();

  const download = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download PDF' }).click();
  expect((await download).suggestedFilename()).toMatch(/report v1\.pdf$/);
});

test('Business Owner sees an empty, scoped reports page and cannot generate', async ({ page, signInAs }) => {
  await signInAs('Business Owner');
  await page.goto('/reports');
  await expect(page.getByRole('heading', { name: 'No reports yet' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Generate PDF' })).toHaveCount(0);
});
