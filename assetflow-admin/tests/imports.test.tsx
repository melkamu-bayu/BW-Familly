import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ToastProvider } from '../src/components/ui';

const cats = {
  limits: { max_file_mb: 5, max_rows: 5000, formats: ['xlsx', 'csv'] },
  categories: ['product', 'purchase', 'sale', 'revenue', 'expense'].map((k) => ({
    key: k, title: k[0].toUpperCase() + k.slice(1), description: `${k} description`, notes: [], allowed: k !== 'product', can_update: k === 'revenue',
    columns: [{ header: 'Amount', required: true, help: 'ETB' }],
    modes: [{ key: 'create', description: 'Create new: x' }, { key: 'skip_duplicates', description: 'Skip duplicates: y' }, { key: 'update', description: 'Update existing: z' }, { key: 'strict', description: 'Strict: w' }],
  })),
};
const summary = { total_rows: 3, valid_rows: 2, invalid_rows: 1, duplicate_rows: 0, records: 3, new_records: 2, existing_records: 0, invalid_records: 1, errors: 1, warnings: 0,
  financial: { new_amount: '300.00', existing_amount: '0', currency: 'ETB', account_impact_new: [{ account: 'Main Cash', change: '300.00' }] }, new_customers: [] };
const batch = { id: 'b1', category: 'revenue', filename: 'rev.xlsx', file_format: 'xlsx', status: 'validated', created_at: '2026-12-09T10:00:00Z', summary,
  issues: [{ row: 4, column: 'Amount', severity: 'error', message: 'Invalid amount' }],
  records: [{ rows: [2], status: 'new', label: 'R-1', fields: { txn_date: '2026-11-01', category: 'other', business_unit: 'Shops', account: 'Main Cash', amount: '100.00' } },
            { rows: [3], status: 'new', label: 'R-2', fields: { txn_date: '2026-11-02', category: 'other', business_unit: 'Shops', account: 'Main Cash', amount: '200.00' } },
            { rows: [4], status: 'invalid', label: 'R-3', fields: null }] };

const get = vi.fn();
const post = vi.fn();
const upload = vi.fn();
vi.mock('../src/lib/api', () => ({
  api: { get: (...a: unknown[]) => get(...a), post: (...a: unknown[]) => post(...a) },
  upload: (...a: unknown[]) => upload(...a),
  download: vi.fn(() => Promise.resolve()),
}));

async function renderPage() {
  const Imports = (await import('../src/pages/Imports')).default;
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><ToastProvider><Imports /></ToastProvider></QueryClientProvider>);
}

describe('Import Center', () => {
  beforeEach(() => {
    get.mockReset(); post.mockReset(); upload.mockReset();
    get.mockImplementation((p: string) => Promise.resolve(p === '/imports/categories' ? cats : { items: [] }));
  });

  it('shows categories and blocks ones without permission', async () => {
    await renderPage();
    expect(await screen.findByTestId('import-cat-revenue')).toBeEnabled();
    expect(screen.getByTestId('import-cat-product')).toBeDisabled();
  });

  it('rejects unsupported files before uploading', async () => {
    await renderPage();
    await userEvent.click(await screen.findByTestId('import-cat-revenue'));
    await userEvent.upload(screen.getByTestId('import-file'), new File(['x'], 'data.pdf', { type: 'application/pdf' }), { applyAccept: false });
    expect(await screen.findByText('Choose an .xlsx or .csv file.')).toBeInTheDocument();
    expect(upload).not.toHaveBeenCalled();
  });

  it('uploads, previews with row errors, and confirms the chosen mode', async () => {
    upload.mockImplementation((_p: string, _f: File, onProgress: (n: number) => void) => { onProgress(0.5); return Promise.resolve(batch); });
    post.mockResolvedValue({ ...batch, status: 'partially_completed', mode: 'skip_duplicates', created_count: 2, updated_count: 0, skipped_count: 0, failed_count: 1,
      result: { status: 'partially_completed', records: [{ label: 'R-3', rows: [4], outcome: 'failed', message: 'Invalid row(s)' }], created_parties: { customers: [] } } });
    await renderPage();
    await userEvent.click(await screen.findByTestId('import-cat-revenue'));
    await userEvent.upload(screen.getByTestId('import-file'), new File(['x'], 'rev.xlsx'));
    expect(upload).toHaveBeenCalledWith('/imports/revenue/validate', expect.any(File), expect.any(Function));
    expect(await screen.findByText('Invalid amount')).toBeInTheDocument();
    expect(screen.getByTestId('impact-amount')).toHaveTextContent('300');
    expect(screen.getByTestId('mode-outcome')).toHaveTextContent('2 new record(s) will be created');
    await userEvent.click(screen.getByRole('radio', { name: /Strict/ }));
    expect(screen.getByTestId('mode-outcome')).toHaveTextContent('NOTHING will be imported');
    await userEvent.click(screen.getByRole('radio', { name: /Skip duplicates/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Confirm import' }));
    await waitFor(() => expect(post).toHaveBeenCalledWith('/imports/batches/b1/execute', { mode: 'skip_duplicates' }));
    expect(await screen.findByTestId('import-result')).toHaveTextContent('Not imported');
    expect(screen.getByText(/R-3 \(row 4\)/)).toBeInTheDocument();
  });

  it('shows a server validation failure', async () => {
    upload.mockRejectedValue(new Error('Required column(s) missing: Amount.'));
    await renderPage();
    await userEvent.click(await screen.findByTestId('import-cat-revenue'));
    await userEvent.upload(screen.getByTestId('import-file'), new File(['x'], 'rev.csv'));
    expect(await screen.findByText(/Required column\(s\) missing/)).toBeInTheDocument();
  });

  it('disables update mode without update permission', async () => {
    upload.mockResolvedValue({ ...batch, category: 'expense' });
    await renderPage();
    await userEvent.click(await screen.findByTestId('import-cat-expense'));
    await userEvent.upload(screen.getByTestId('import-file'), new File(['x'], 'e.xlsx'));
    expect(await screen.findByRole('radio', { name: /Update existing/ })).toBeDisabled();
  });
});
