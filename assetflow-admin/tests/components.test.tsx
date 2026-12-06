import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DataTable } from '../src/components/ui';
import Login from '../src/pages/Login';
import { AuthProvider } from '../src/lib/auth';

describe('DataTable', () => {
  const rows = [{ id: '1', name: 'Bravo', n: 2 }, { id: '2', name: 'Alpha', n: 1 }];
  const cols = [
    { key: 'name', header: 'Name', render: (r: (typeof rows)[0]) => r.name, sortValue: (r: (typeof rows)[0]) => r.name },
    { key: 'n', header: 'N', render: (r: (typeof rows)[0]) => r.n, numeric: true },
  ];
  it('renders rows and sorts by a column', async () => {
    render(<DataTable rows={rows} columns={cols} />);
    let cells = screen.getAllByRole('cell').filter((c) => /Alpha|Bravo/.test(c.textContent ?? ''));
    expect(cells.map((c) => c.textContent)).toEqual(['Bravo', 'Alpha']);
    await userEvent.click(screen.getByRole('button', { name: /Name/ }));
    cells = screen.getAllByRole('cell').filter((c) => /Alpha|Bravo/.test(c.textContent ?? ''));
    expect(cells.map((c) => c.textContent)).toEqual(['Alpha', 'Bravo']);
    expect(screen.getByText('2 records')).toBeInTheDocument();
  });
  it('shows an empty state', () => {
    render(<DataTable rows={[]} columns={cols} empty="Nothing here" />);
    expect(screen.getByText('Nothing here')).toBeInTheDocument();
  });
});

describe('Login', () => {
  afterEach(() => vi.restoreAllMocks());
  it('validates before calling the API and shows server errors', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ error: 'Invalid credentials' }), { status: 401 }));
    render(<AuthProvider><Login /></AuthProvider>);
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Enter your email and password.');
    await userEvent.type(screen.getByLabelText('Email'), 'nope');
    await userEvent.type(screen.getByLabelText('Password'), 'secret');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(screen.getByRole('alert')).toHaveTextContent('valid email');
    expect(fetchSpy).not.toHaveBeenCalledWith(expect.stringContaining('/auth/login'), expect.anything());
    await userEvent.clear(screen.getByLabelText('Email'));
    await userEvent.type(screen.getByLabelText('Email'), 'admin@assetflow.app');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByText('Incorrect email or password.')).toBeInTheDocument();
  });
});
