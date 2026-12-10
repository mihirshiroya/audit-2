import { test, expect, type DemoRole } from './fixtures';

const scenarios: { role: DemoRole; links: string[]; deniedPath: string }[] = [
  {
    role: 'Admin',
    links: ['Overview', 'Engagements', 'Data', 'Transactions', 'Findings', 'Investigations', 'Controls',
      'Vendors', 'Policies', 'Reports', 'Assistant', 'AI', 'Audit logs', 'Settings', 'Admin'],
    deniedPath: '/remediation',
  },
  {
    role: 'Auditor',
    links: ['Overview', 'Engagements', 'Data', 'Transactions', 'Findings', 'Investigations', 'Controls',
      'Vendors', 'Remediation', 'Policies', 'Reports', 'Assistant', 'AI'],
    deniedPath: '/admin',
  },
  {
    role: 'Risk Manager',
    links: ['Overview', 'Engagements', 'Transactions', 'Findings', 'Investigations', 'Controls',
      'Vendors', 'Remediation', 'Policies', 'Reports', 'Assistant', 'AI'],
    deniedPath: '/data',
  },
  {
    role: 'Business Owner',
    links: ['Overview', 'Remediation', 'Reports'],
    deniedPath: '/findings',
  },
];

for (const { role, links, deniedPath } of scenarios) {
  test(`${role} signs in and sees the permitted workspace`, async ({ page, signInAs }) => {
    const email = await signInAs(role);
    await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();

    const navigation = page.getByRole('navigation', { name: 'Audit workspace' });
    await expect(navigation.getByRole('link')).toHaveText(links);

    await page.goto('/profile');
    const profile = page.getByRole('main');
    await expect(profile.getByText(email, { exact: true }).first()).toBeVisible();
    await expect(profile.getByLabel('Account role')).toHaveText(role);

    if (role === 'Admin') {
      await page.goto('/admin/users');
      const users = page.getByRole('table', { name: 'Users' });
      const nameColumn = users.getByRole('columnheader', { name: 'Name' });
      await nameColumn.getByRole('button').click();
      await expect(page).toHaveURL('/admin/users?ordering=name');
      await expect(nameColumn).toHaveAttribute('aria-sort', 'ascending');
    }

    await page.goto(deniedPath);
    await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible();
  });
}
