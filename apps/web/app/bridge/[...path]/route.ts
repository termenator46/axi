import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
type Context = { params: Promise<{ path: string[] }> };

async function forward(req: NextRequest, ctx: Context) {
  const { path } = await ctx.params;
  if (
    !["v1", "health"].includes(path[0]) ||
    path.some((p) => !/^[a-zA-Z0-9_-]+$/.test(p))
  ) {
    return new Response(null, { status: 404 });
  }
  if (
    req.method !== "GET" &&
    req.headers.get("origin") &&
    new URL(req.headers.get("origin")!).host !== req.headers.get("host")
  ) {
    return new Response(null, { status: 403 });
  }
  const upstream = new URL(
    path.join("/"),
    (process.env.AXI_API_ORIGIN || "http://127.0.0.1:8000") + "/",
  );
  upstream.search = req.nextUrl.search;
  const headers = new Headers();
  for (const k of [
    "content-type",
    "cookie",
    "x-csrf-token",
    "x-axi-client",
    "idempotency-key",
    "last-event-id",
  ]) {
    const v = req.headers.get(k);
    if (v) headers.set(k, v);
  }
  if (Number(req.headers.get("content-length") || "0") > 350000)
    return new Response(null, { status: 413 });
  const body = req.method === "GET" ? undefined : await req.text();
  if (body && body.length > 350000) return new Response(null, { status: 413 });
  const res = await fetch(upstream, {
    method: req.method,
    headers,
    body,
    cache: "no-store",
    redirect: "error",
    signal: req.signal,
  });
  const out = new Headers({ "cache-control": "no-store" });
  for (const k of [
    "content-type",
    "set-cookie",
    "x-request-id",
    "x-accel-buffering",
  ]) {
    const v = res.headers.get(k);
    if (v) out.set(k, v);
  }
  return new Response(res.body, { status: res.status, headers: out });
}
export { forward as GET, forward as POST };
