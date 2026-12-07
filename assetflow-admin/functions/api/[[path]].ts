/**
 * Same-origin API proxy: https://<admin>/api/* -> assetflow-api Worker.
 *
 * Uses a Service Binding (Cloudflare-internal call, no public hop), so the
 * browser never contacts *.workers.dev and needs no CORS preflight.
 * The original headers (incl. CF-Connecting-IP used for rate limiting) are
 * forwarded unchanged.
 */
interface Env {
  API: { fetch: (request: Request) => Promise<Response> };
}

export const onRequest = async ({ request, env }: { request: Request; env: Env }): Promise<Response> => {
  if (!env.API) {
    return new Response(JSON.stringify({ success: false, error: 'API binding is not configured.' }), {
      status: 503,
      headers: { 'Content-Type': 'application/json' },
    });
  }
  const incoming = new URL(request.url);
  const target = new URL(incoming.pathname + incoming.search, 'https://assetflow-api.internal');
  return env.API.fetch(new Request(target.toString(), request));
};
