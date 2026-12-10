import { test, expect } from './fixtures';

test('auditor asks the assistant, sees cited sources and opens the agent trace', async ({ page, signInAs }) => {
  await signInAs('Auditor');
  await page.goto('/assistant');
  await expect(page.getByRole('heading', { level: 1, name: 'Assistant' })).toBeVisible();

  await page.getByLabel('Your question').fill('Which policy clauses cover duplicate payments?');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();

  const answer = page.getByRole('article', { name: /Answer to: Which policy clauses/ });
  await expect(answer).toBeVisible({ timeout: 30_000 });
  await expect(answer.getByText(/AI disabled|Gemini draft|AI unavailable|AI quota/)).toBeVisible();
  await expect(answer.getByRole('region', { name: 'Sources' }).getByRole('listitem').first()).toBeVisible();

  await answer.getByRole('link', { name: 'View trace' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Agent trace' })).toBeVisible();
  await expect(page.getByRole('img', { name: 'Assistant workflow graph with node status' })).toBeVisible();
  await expect(page.getByText('tool · search_policy_clauses').first()).toBeVisible();
});

test('notifications bell opens the inbox', async ({ page, signInAs }) => {
  await signInAs('Risk Manager');
  await page.getByRole('button', { name: /^Notifications/ }).click();
  await expect(page.getByRole('menu').getByText('Notifications', { exact: true })).toBeVisible();
});

test('Business Owner cannot open the assistant', async ({ page, signInAs }) => {
  await signInAs('Business Owner');
  await page.goto('/assistant');
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible();
});
