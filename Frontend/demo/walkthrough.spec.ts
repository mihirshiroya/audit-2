import { test, expect } from '../e2e/fixtures';
import { uploadFixture } from '../e2e/helpers';
import type { Page } from '@playwright/test';

/**
 * Narrated walkthrough recorded as the project demo video. It follows the PRD §21 story
 * (upload → run → investigate → cite policy → approve → report) and then shows the
 * Phase 10–11 surfaces. Captions are injected into the page so they appear in the recording.
 */
async function caption(page: Page, text: string, hold = 2200) {
  await page.evaluate(message => {
    let bar = document.getElementById('demo-caption');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'demo-caption';
      bar.setAttribute('aria-hidden', 'true');
      Object.assign(bar.style, {
        position: 'fixed', left: '50%', bottom: '28px', transform: 'translateX(-50%)', zIndex: '2147483647',
        maxWidth: '78%', padding: '12px 20px', borderRadius: '10px', font: '500 18px/1.45 system-ui, sans-serif',
        color: '#f8fafc', background: 'rgba(15, 23, 42, 0.92)', boxShadow: '0 8px 24px rgba(0,0,0,.35)',
        textAlign: 'center', pointerEvents: 'none',
      });
      document.body.appendChild(bar);
    }
    bar.textContent = message;
  }, text);
  await page.waitForTimeout(hold);
}

async function signOutAndIn(page: Page, signInAs: (role: 'Admin' | 'Auditor' | 'Risk Manager' | 'Business Owner') => Promise<string>, role: Parameters<typeof signInAs>[0]) {
  await page.context().clearCookies();
  await signInAs(role);
}

test('Audit Copilot product walkthrough', async ({ page, signInAs }) => {
  const stamp = Date.now();
  const engagementName = `Q4 P2P review ${stamp}`;

  await page.goto('/login');
  await caption(page, 'Audit Copilot: rules-first procure-to-pay auditing with ML prioritisation and cited AI drafts.', 3200);

  await signInAs('Auditor');
  await caption(page, 'Signed in as the Auditor. Navigation is gated by server-side role capabilities.');

  await uploadFixture(page, `Demo ledger ${stamp}`);
  await caption(page, 'Upload a 500-row synthetic P2P ledger. Columns are mapped and every row is validated before loading.', 3000);
  await page.mouse.wheel(0, 500);
  await page.waitForTimeout(1200);

  await page.goto('/engagements/new');
  await caption(page, 'Create an audit engagement with a department, period and objectives.');
  await page.getByLabel('Engagement name').fill(engagementName);
  await page.getByLabel('Department').selectOption({ label: 'Procurement' });
  await page.getByLabel('Period start').fill('2025-04-01');
  await page.getByLabel('Period end').fill('2026-03-31');
  await page.getByRole('button', { name: 'Create engagement' }).click();

  await caption(page, 'Run detection: 13 versioned rules run first, then the ML model re-ranks findings.');
  await page.getByRole('button', { name: 'Run detection' }).click();
  const history = page.getByRole('list', { name: 'Run history' });
  await expect(history.getByRole('listitem').first()).toContainText('completed', { timeout: 120_000 });
  await caption(page, 'The run is persisted with the dataset, rule and model versions it used.');

  await history.getByRole('link', { name: 'View findings' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Findings' })).toBeVisible();
  await caption(page, 'Findings are ranked by blended risk score. Filter by rule, severity, status or department.');
  await page.getByLabel('Rule').selectOption('R-001');
  const table = page.getByRole('table', { name: 'Findings' });
  await expect(table.locator('tbody tr')).toHaveCount(1);
  await table.locator('tbody tr').first().getByRole('link').click();
  const findingUrl = page.url();

  await expect(page.getByRole('table', { name: 'Evidence' })).toContainText('Duplicate payment');
  await caption(page, 'A duplicate payment: the evidence sits beside the conclusion, with the rule and its threshold.', 3000);
  await page.mouse.wheel(0, 600);
  await caption(page, 'The mapped policy clause is cited. With Gemini off, the deterministic rule mapping is shown and labelled.', 3000);
  await page.mouse.wheel(0, 600);
  await caption(page, 'SHAP explains the model score with its top three signed features. It is a priority, not a fraud probability.', 3000);

  const approval = page.getByRole('region', { name: 'Approval' });
  await approval.scrollIntoViewIfNeeded();
  await approval.getByLabel('Confirmed exception').check();
  await approval.getByLabel('Basis for the conclusion').fill('Same invoice paid twice; no reversal or recovery on file.');
  await caption(page, 'The Auditor proposes a conclusion. AI output is only ever a draft until a human decides.');
  await approval.getByRole('button', { name: 'Submit for approval' }).click();
  await expect(page.getByText('Awaiting approval').first()).toBeVisible();

  await signOutAndIn(page, signInAs, 'Risk Manager');
  await page.goto(findingUrl);
  await expect(approval).toContainText('proposes');
  await caption(page, 'Signed in as the Risk Manager, the only role that can approve a finding.');
  await approval.getByLabel('Decision comment').fill('Agreed. Raise recovery with the vendor.');
  await approval.getByRole('button', { name: 'Approve' }).click();
  const timeline = page.getByRole('list', { name: 'Review history' });
  await expect(timeline.getByRole('listitem')).toHaveCount(2);
  await caption(page, 'Every decision is an immutable audit event with actor, time, evidence snapshot and policy version.', 3000);

  await page.goto('/reports');
  await expect(page.getByRole('heading', { level: 1, name: 'Reports' })).toBeVisible();
  await page.getByLabel('Engagement', { exact: true }).selectOption({ label: engagementName });
  await caption(page, 'Generate the report: PDF, DOCX or an Excel finding register, versioned and hashed.');
  await page.getByRole('button', { name: 'Generate PDF' }).click();
  const reports = page.getByRole('list', { name: 'Generated reports' });
  await expect(reports.getByRole('listitem').first()).toContainText(engagementName, { timeout: 60_000 });
  await expect(page.locator('iframe[title^="Preview of"]')).toBeVisible();
  await caption(page, 'The report includes approved exceptions, citations, limitations and the model risk card.', 3200);

  await page.goto('/dashboard');
  await caption(page, 'The overview shows audited volume, flagged volume, deduplicated exposure and risk by department.', 3200);

  await page.goto('/assistant');
  await expect(page.getByRole('heading', { level: 1, name: 'Assistant' })).toBeVisible();
  await page.getByLabel('Your question').fill('Which policy clauses cover duplicate payments?');
  await caption(page, 'The assistant answers through read-only, organisation-scoped tools and cites its sources.');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  const answer = page.getByRole('article', { name: /Answer to: Which policy clauses/ });
  await expect(answer).toBeVisible({ timeout: 60_000 });
  await caption(page, 'Sources are listed under every answer.', 2400);
  await answer.getByRole('link', { name: 'View trace' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Agent trace' })).toBeVisible();
  await caption(page, 'The LangGraph trace: plan, gather, retrieve, compose, verify, finalise, with each tool call.', 3200);

  await page.goto('/ai');
  await expect(page.getByRole('heading', { level: 1, name: 'Policy evaluation' })).toBeVisible();
  await caption(page, 'AI evaluation: retrieval hit@5, citation accuracy and refusals on a 50-case gold set, plus model metrics.', 3200);
  await page.mouse.wheel(0, 700);
  await page.waitForTimeout(1500);

  await page.goto('/vendors');
  await caption(page, 'Vendor risk: bank-change timelines and risk indicators per vendor.');

  await signOutAndIn(page, signInAs, 'Business Owner');
  await page.goto('/remediation');
  await caption(page, 'A Business Owner sees only their assigned corrective actions and submits evidence for them.', 3000);
  await page.goto('/findings');
  await caption(page, 'They cannot open findings or run audits: access is denied by the server, not just hidden.', 3000);

  await caption(page, 'Findings are review leads, not proof of fraud. All data shown is synthetic.', 3200);
});
