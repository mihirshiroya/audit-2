import '@testing-library/jest-dom/vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { ColumnDef } from '@tanstack/react-table';
import { ConfirmDialog } from './ConfirmDialog';
import { DataTable } from './DataTable';
import { RiskScore } from './RiskScore';
import { useDataTableParams } from './useDataTableParams';

afterEach(cleanup);

const tableRows = [{ name: 'Monthly ledger', id: '1' }];
const columns: ColumnDef<(typeof tableRows)[number]>[] = [{ accessorKey: 'name', header: 'Name' }];

function TableFixture() {
  const controls = useDataTableParams({
    filterKeys: ['status'],
    sortKeys: ['name'],
    defaultOrdering: '-name',
  });
  const { search } = useLocation();
  const navigate = useNavigate();

  return (
    <>
      <button type="button" onClick={() => controls.setFilters({ status: 'open' })}>Filter open records</button>
      <button type="button" onClick={() => navigate(-1)}>Go back</button>
      <output data-testid="query-string">{search}</output>
      <DataTable
        label="Ledgers"
        rows={tableRows}
        columns={columns}
        rowCount={80}
        controls={controls}
        getRowId={(row) => row.id}
      />
    </>
  );
}

describe('DataTable', () => {
  it('restores paging, preserves unrelated URL parameters, and resets the page for filter and sort changes', async () => {
    const user = userEvent.setup();
    render(<MemoryRouter initialEntries={['/?scope=monthly&page=3']}><TableFixture /></MemoryRouter>);

    expect(screen.getByRole('table', { name: 'Ledgers' })).toBeInTheDocument();
    expect(screen.getByText('21–21 of 80')).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Name' })).toHaveAttribute('aria-sort', 'descending');

    await user.click(screen.getByRole('button', { name: 'Filter open records' }));
    expect(screen.getByTestId('query-string')).toHaveTextContent('?scope=monthly&status=open');
    await user.click(screen.getByRole('button', { name: 'Next page' }));
    expect(screen.getByTestId('query-string')).toHaveTextContent('?scope=monthly&status=open&page=2');
    await user.click(screen.getByRole('button', { name: 'Name' }));
    expect(screen.getByRole('columnheader', { name: 'Name' })).toHaveAttribute('aria-sort', 'ascending');
    expect(screen.getByTestId('query-string')).toHaveTextContent('?scope=monthly&status=open&ordering=name');

    await user.click(screen.getByRole('button', { name: 'Go back' }));
    expect(screen.getByText('11–11 of 80')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Rows per page'), '25');
    expect(screen.getByTestId('query-string')).toHaveTextContent('?scope=monthly&status=open&limit=25');
  });
});

describe('ConfirmDialog', () => {
  it('lets the user cancel and keeps the dialog available if confirmation fails', async () => {
    const user = userEvent.setup();
    const confirm = vi.fn().mockRejectedValueOnce(new Error('Failed')).mockResolvedValueOnce(undefined);
    render(<ConfirmDialog
      trigger={<button type="button">Delete row</button>}
      title="Delete this row?"
      description="This permanently removes the ledger row."
      confirmLabel="Delete ledger row"
      destructive
      onConfirm={confirm}
    />);

    await user.click(screen.getByRole('button', { name: 'Delete row' }));
    const dialog = screen.getByRole('alertdialog', { name: 'Delete this row?' });
    expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(confirm).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Delete row' }));
    await user.click(screen.getByRole('button', { name: 'Delete ledger row' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The action failed. Try again.');
    await user.click(screen.getByRole('button', { name: 'Delete ledger row' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(confirm).toHaveBeenCalledTimes(2);
  });
});

describe('RiskScore', () => {
  it.each([[49.9, 'low'], [50, 'medium'], [80, 'high']])('exposes the score %s with %s risk', (score, band) => {
    render(<RiskScore score={score} />);
    expect(screen.getByRole('meter', { name: 'Risk score' })).toHaveAttribute('aria-valuetext', `${score} out of 100, ${band} risk`);
  });
});
