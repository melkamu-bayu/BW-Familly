import { ApiError, api, buildUrl, request, tokens } from '../src/lib/api';

function jsonResponse(status: number, body: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

describe('api client', () => {
  afterEach(() => { vi.restoreAllMocks(); tokens.clear(); });

  it('builds URLs and drops empty query values', () => {
    const url = buildUrl('/revenue', { page: 2, category: '', date_from: undefined, x: 'a b' });
    expect(url).toContain('/revenue?page=2&x=a+b');
    expect(url).not.toContain('category');
  });

  it('surfaces the API error message', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(jsonResponse(400, { success: false, error: 'Insufficient stock' }));
    await expect(api.get('/x')).rejects.toMatchObject({ status: 400, message: 'Insufficient stock' });
  });

  it('turns validation errors into a field message', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(jsonResponse(422, { error: 'Validation failed', detail: [{ loc: ['body', 'amount'], msg: 'Input should be greater than 0' }] }));
    await expect(api.post('/x', {})).rejects.toThrow('amount: Input should be greater than 0');
  });

  it('reports network failures as status 0', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'));
    const err = (await api.get('/x').catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
  });

  it('retries a 503 (database waking up) and then succeeds', async () => {
    const spy = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse(503, { error: 'Database temporarily unavailable. Please retry.' }))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));
    await expect(api.post('/auth/login', {})).resolves.toEqual({ ok: true });
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('refreshes once for concurrent 401s and retries each request', async () => {
    tokens.set('old-access', 'refresh-1');
    let refreshCalls = 0;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh')) {
        refreshCalls += 1;
        await new Promise((r) => setTimeout(r, 10));
        return jsonResponse(200, { access_token: 'new-access', refresh_token: 'refresh-2' });
      }
      const auth = (init?.headers as Record<string, string>).Authorization;
      return auth === 'Bearer new-access' ? jsonResponse(200, { ok: true }) : jsonResponse(401, { error: 'expired' });
    });
    const results = await Promise.all([request('/a'), request('/b'), request('/c')]);
    expect(results).toEqual([{ ok: true }, { ok: true }, { ok: true }]);
    expect(refreshCalls).toBe(1);
    expect(tokens.refresh).toBe('refresh-2');
  });
});
