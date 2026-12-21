import { NextResponse } from "next/server";

/**
 * Runtime proxy from the browser-facing `/api/*` path to the FastAPI service.
 *
 * `BACKEND_INTERNAL_URL` is read per request, never baked into the build, so
 * the same frontend image works with any backend host or container name.
 * A bare `host:port` value (for example from Render private networking) gets
 * an `http://` prefix.
 */
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ path: string[] }> };

function backendBaseUrl(): string {
  const raw = (process.env.BACKEND_INTERNAL_URL ?? "http://127.0.0.1:8000").trim();
  const withScheme = /^https?:\/\//i.test(raw) ? raw : `http://${raw}`;
  return withScheme.replace(/\/$/, "");
}

async function proxy(request: Request, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  const incoming = new URL(request.url);
  const encodedPath = path.map((segment) => encodeURIComponent(segment)).join("/");
  const target = `${backendBaseUrl()}/api/${encodedPath}${incoming.search}`;

  const headers = new Headers();
  const accept = request.headers.get("accept");
  if (accept) headers.set("accept", accept);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  const requestId = request.headers.get("x-request-id");
  if (requestId) headers.set("x-request-id", requestId);
  const cookie = request.headers.get("cookie");
  if (cookie) headers.set("cookie", cookie);
  const csrfToken = request.headers.get("x-csrf-token");
  if (csrfToken) headers.set("x-csrf-token", csrfToken);
  const authorization = request.headers.get("authorization");
  if (authorization) headers.set("authorization", authorization);

  const hasBody = !["GET", "HEAD"].includes(request.method);
  const body = hasBody ? await request.arrayBuffer() : undefined;

  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
    });

    const responseHeaders = new Headers();
    for (const name of ["content-type", "x-request-id", "retry-after"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    const getSetCookie = (upstream.headers as Headers & { getSetCookie?: () => string[] }).getSetCookie;
    if (typeof getSetCookie === "function") {
      for (const sc of getSetCookie.call(upstream.headers)) {
        responseHeaders.append("set-cookie", sc);
      }
    } else {
      const sc = upstream.headers.get("set-cookie");
      if (sc) responseHeaders.set("set-cookie", sc);
    }

    if (request.method === "HEAD" || upstream.status === 204) {
      return new Response(null, { status: upstream.status, headers: responseHeaders });
    }

    return new Response(await upstream.arrayBuffer(), {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json(
      {
        error: {
          code: "backend_unreachable",
          message: "Could not reach the Fog Mode API. Check BACKEND_INTERNAL_URL and the backend state.",
          details: {},
        },
      },
      { status: 502 },
    );
  }
}

export {
  proxy as DELETE,
  proxy as GET,
  proxy as HEAD,
  proxy as OPTIONS,
  proxy as PATCH,
  proxy as POST,
  proxy as PUT,
};
