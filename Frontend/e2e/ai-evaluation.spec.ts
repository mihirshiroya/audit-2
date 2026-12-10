import { test, expect } from './fixtures';

test('auditor sees retrieval metrics on the 50-case policy gold set without a Gemini key', async ({ page, signInAs }) => {
  await signInAs('Auditor');
  await page.goto('/ai');
  await expect(page.getByRole('heading', { level: 1, name: 'Policy evaluation' })).toBeVisible();
  await expect(page.getByText(/on 50 labeled cases/)).toBeVisible();
  await expect(page.getByRole('table', { name: 'Answerability confusion matrix' })).toBeVisible();
  await expect(page.getByRole('img', { name: /Precision versus recall/ })).toBeVisible();
  await expect(page.getByRole('table', { name: 'Gold cases' }).getByRole('row')).toHaveCount(51);
});

test('Business Owner cannot open the AI evaluation page', async ({ page, signInAs }) => {
  await signInAs('Business Owner');
  await page.goto('/ai');
  await expect(page.getByRole('heading', { name: 'Policy evaluation' })).toHaveCount(0);
});
