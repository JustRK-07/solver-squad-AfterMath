/**
 * Forwards the browser's calls to the FastAPI backend. There is no canned fallback: if the
 * backend is down, the page says so.
 */
export const dynamic = "force-dynamic";

const ALLOWED = [
  /^health$/,
  /^(diagnose|outcomes|memory|changes|evaluation|reset)$/,
  /^incidents\/INC-\d+\/postmortem$/,
];

async function forward(request: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const path = (await params).path.join("/");
  if (!ALLOWED.some((rule) => rule.test(path))) {
    return Response.json({ detail: "Not found." }, { status: 404 });
  }
  const base = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
  try {
    const reply = await fetch(`${base}/${path === "health" ? "" : "api/"}${path}`, {
      method: request.method,
      headers: { "content-type": "application/json" },
      body: request.method === "POST" ? await request.text() : undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(45_000),
    });
    return new Response(reply.body, {
      status: reply.status,
      headers: { "content-type": reply.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return Response.json({ detail: "The backend is not reachable." }, { status: 502 });
  }
}

export { forward as GET, forward as POST };
