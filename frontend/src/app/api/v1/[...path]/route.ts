// Runtime proxy to the NAVI API: BACKEND_ORIGIN is read at request time, so changing port needs no rebuild.
export const dynamic = "force-dynamic";

const FORWARDED_REQUEST = ["content-type", "origin", "accept"];
const FORWARDED_RESPONSE = ["content-type", "content-disposition", "cache-control", "x-accel-buffering"];
const TIMEOUT_MS = 120_000;

async function proxy(request: Request): Promise<Response> {
  const backend = (process.env.BACKEND_ORIGIN ?? "http://127.0.0.1:8100").replace(/\/$/, "");
  const { pathname, search } = new URL(request.url);
  const headers = new Headers();
  for (const name of FORWARDED_REQUEST) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  let upstream: Response;
  try {
    upstream = await fetch(`${backend}${pathname}${search}`, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return Response.json({ error: { code: "backend_unreachable", message: "NAVI is not responding. Check that the program is still running." } }, { status: 502 });
  }
  const out = new Headers();
  for (const name of FORWARDED_RESPONSE) {
    const value = upstream.headers.get(name);
    if (value) out.set(name, value);
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE, proxy as OPTIONS };
