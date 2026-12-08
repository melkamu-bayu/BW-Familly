/**
 * Same-origin API proxy: https://<admin>/api/* -> assetflow-api Worker.
 *
 * Uses a Service Binding (Cloudflare-internal call, no public hop), so the
 * browser never contacts *.workers.dev and needs no CORS preflight.
 * Original headers (incl. CF-Connecting-IP used for rate limiting) are kept.
 *
 * On the Cloudflare Free plan a cold Python isolate can exceed the CPU limit
 * (error 1102). The proxy retries such platform failures (up to 4 attempts); every money
 * write carries an idempotency key, so a retry cannot double-post. If it
 * still fails, the browser gets a JSON error instead of a bare HTML page.
 */
interface Env {
  API: { fetch: (request: Request) => Promise<Response> };
}

const BUSY = 'The BW Familly Asset Manager server is busy. Please try again in a moment.';

const json = (status: number, error: string) =>
  new Response(JSON.stringify({ success: false, error, detail: error }), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });

/** A failure produced by the platform (crash / CPU limit), not by the API itself. */
const isPlatformFailure = (r: Response) =>
  r.status >= 500 && !(r.headers.get('Content-Type') ?? '').includes('application/json');

export const onRequest = async ({ request, env }: { request: Request; env: Env }): Promise<Response> => {
  if (!env.API) return json(503, 'API binding is not configured.');

  const incoming = new URL(request.url);
  const target = new URL(incoming.pathname + incoming.search, 'https://assetflow-api.internal').toString();
  // Buffer the body so the request can be replayed once.
  const body = ['GET', 'HEAD'].includes(request.method) ? undefined : await request.arrayBuffer();
  const send = () =>
    env.API.fetch(new Request(target, { method: request.method, headers: request.headers, body, redirect: 'manual' }));

  for (let attempt = 1; attempt <= 4; attempt++) {
    try {
      const res = await send();
      if (!isPlatformFailure(res)) return res;
    } catch {
      /* platform exception: retry */
    }
    if (attempt < 4) await new Promise((r) => setTimeout(r, 250 * attempt));
  }
  return json(503, BUSY);
};
