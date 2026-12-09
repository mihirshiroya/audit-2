import { readdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, type Page } from '@playwright/test';

const here = path.dirname(fileURLToPath(import.meta.url));
export const FIXTURE_DIR = path.resolve(here, '../../data/fixtures/p2p-500');

export const fixtureFiles = () =>
  readdirSync(FIXTURE_DIR)
    .filter(name => name.endsWith('.csv'))
    .map(name => path.join(FIXTURE_DIR, name));

/** Upload the 500-row fixture as a new dataset on /data, validate it and wait for the loaded profile. */
export async function uploadFixture(page: Page, name: string) {
  await page.goto('/data');
  await expect(page.getByRole('heading', { level: 1, name: 'Data sources' })).toBeVisible();
  await page.getByLabel('Dataset name').fill(name);
  await page.getByLabel('CSV or XLSX files', { exact: true }).setInputFiles(fixtureFiles());
  await expect(page.getByRole('list', { name: 'Selected files' }).getByRole('listitem')).toHaveCount(10);
  await page.getByRole('button', { name: 'Upload files' }).click();

  await expect(page.getByRole('heading', { name: 'Map columns' })).toBeVisible();
  await page.getByRole('button', { name: 'Validate and load' }).click();
  await expect(page.getByRole('heading', { name: 'Quality profile' })).toBeVisible({ timeout: 60_000 });
}
