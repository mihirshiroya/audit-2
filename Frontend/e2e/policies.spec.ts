import { test, expect } from './fixtures';
import { uploadFixture } from './helpers';

// Requires `manage.py seed_policies`. Gemini is not configured in local E2E, so drafts report "AI disabled".

test('Auditor browses the seeded policy, uploads a new version and searches its clauses', async ({ page, signInAs }) => {
  const stamp = Date.now();
  await signInAs('Auditor');
  await page.goto('/policies');
  await expect(page.getByRole('heading', { level: 1, name: 'Policies' })).toBeVisible();

  const versions = page.getByRole('navigation', { name: 'Policy versions' });
  await versions.getByRole('heading', { name: 'Procure-to-Pay Policy' }).waitFor();
  await versions.getByRole('region', { name: 'Procure-to-Pay Policy' }).getByRole('button', { name: /Version 1\.0/ }).click();

  const clauses = page.getByRole('list', { name: 'Clauses' });
  for (const id of ['3.1', '3.4', '4.2', '4.5', '5.1', '6.2', '7.1']) {
    await expect(clauses.getByRole('button', { name: new RegExp(`^${id.replace('.', '\\.')}`) })).toBeVisible();
  }
  await clauses.getByRole('button', { name: /^6\.2/ }).click();
  await expect(page.getByRole('heading', { level: 3, name: 'Duplicate payments' })).toBeVisible();
  await expect(page).toHaveURL(/clause=6\.2/);

  const title = `E2E travel policy ${stamp}`;
  await page.getByLabel('Policy title').fill(title);
  await page.getByLabel('Version label').fill('1.0');
  await page.getByLabel('Effective from').fill('2025-04-01');
  await page.getByLabel('Policy file').setInputFiles({
    name: 'travel.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from([
      'Travel Policy', '2. Booking',
      '2.1 Economy class. Flights under six hours must be booked in economy class.',
      '2.2 Advance booking. Book flights at least 14 days before travel.',
      '2.3 Hotels. Hotel stays must use the approved hotel list.',
    ].join('\n')),
  });
  await page.getByRole('button', { name: 'Upload policy' }).click();
  await expect(page.getByRole('heading', { level: 2, name: `${title} v1.0` })).toBeVisible();
  await expect(clauses.getByRole('button')).toHaveCount(3);

  await page.getByRole('searchbox', { name: 'Search clauses' }).fill('hotel');
  await page.getByRole('searchbox', { name: 'Search clauses' }).press('Enter');
  await expect(page).toHaveURL(/q=hotel/);
  await expect(clauses.getByRole('button')).toHaveCount(1);
  await expect(page.locator('mark')).toContainText('Hotel');
});

test('Finding detail shows the applicable clause and reports AI disabled without blocking review', async ({ page, signInAs }) => {
  const stamp = Date.now();
  await signInAs('Auditor');
  await uploadFixture(page, `E2E policy fixture ${stamp}`);
  await page.goto('/engagements/new');
  await page.getByLabel('Engagement name').fill(`E2E policy run ${stamp}`);
  await page.getByLabel('Department').selectOption({ label: 'Accounts Payable' });
  await page.getByLabel('Period start').fill('2025-04-01');
  await page.getByLabel('Period end').fill('2026-03-31');
  await page.getByRole('button', { name: 'Create engagement' }).click();
  await page.getByRole('button', { name: 'Run detection' }).click();
  const history = page.getByRole('list', { name: 'Run history' });
  await expect(history.getByRole('listitem').first()).toContainText('completed', { timeout: 60_000 });
  await history.getByRole('link', { name: 'View findings' }).click();
  await page.getByLabel('Rule').selectOption('R-001');
  await page.getByRole('table', { name: 'Findings' }).locator('tbody tr').first().getByRole('link').click();

  const card = page.getByRole('region', { name: 'Policy assessment' });
  await expect(card.getByText('Clause 6.2')).toBeVisible();
  await expect(card.getByText('Procure-to-Pay Policy v1.0')).toBeVisible();
  await expect(card.getByText('Each invoice may be paid only once.', { exact: false })).toBeVisible();
  await expect(card.getByText('AI disabled.')).toBeVisible();
  await expect(card.getByRole('button', { name: 'Draft assessment' })).toBeDisabled();

  await page.getByText('Under review', { exact: true }).last().click();
  await page.getByRole('button', { name: 'Save review' }).click();
  await expect(page.getByText(/Last updated by/)).toBeVisible();
});

test('Business Owner cannot open policies', async ({ page, signInAs }) => {
  await signInAs('Business Owner');
  await page.goto('/policies');
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible();
});
