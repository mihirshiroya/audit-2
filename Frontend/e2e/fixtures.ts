import { test as base, expect } from '@playwright/test';

export const demoRoles = {
  Admin: 'admin',
  Auditor: 'auditor',
  'Risk Manager': 'risk-manager',
  'Business Owner': 'business-owner',
} as const;

export type DemoRole = keyof typeof demoRoles;

export const test = base.extend<{ signInAs: (role: DemoRole) => Promise<string> }>({
  signInAs: async ({ page }, provide) => {
    await provide(async role => {
      const password = process.env.DEMO_PASSWORD;
      if (!password) throw new Error('Set DEMO_PASSWORD to the password used by seed_demo_users.');

      const email = `${demoRoles[role]}@audit-copilot.test`;
      await page.goto('/login');
      await page.getByLabel('Email address').fill(email);
      await page.getByLabel('Password', { exact: true }).fill(password);
      await page.getByRole('button', { name: 'Sign in', exact: true }).click();
      await expect(page).toHaveURL('/dashboard');
      return email;
    });
  },
});

export { expect };
