import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";

/** Fake one server answer for the next fetch. */
function answer(status: number, type: string, body: BodyInit, extra: Record<string, string> = {}) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status, headers: { "content-type": type, ...extra } })));
}
const json = (o: unknown) => JSON.stringify(o);

afterEach(() => vi.unstubAllGlobals());

describe("api.renderPdf (Person A's POST /api/sessions/{id}/render)", () => {
  it("saves the PDF, with the server's file name", async () => {
    answer(200, "application/pdf", new Blob(["%PDF-1.7"]), { "content-disposition": 'attachment; filename="bolo-seva-demo.pdf"' });
    const r = await api.renderPdf("s1");
    expect(r.ok).toBe(true);
    if (r.ok) expect(r.filename).toBe("bolo-seva-demo.pdf");
  });

  it("knows when the endpoint is not built yet (unknown route)", async () => {
    answer(404, "application/json", json({ error: { code: "not_found", message: "Not Found" } }));
    expect(await api.renderPdf("s1")).toMatchObject({ ok: false, reason: "not_built" });
  });

  it("shows the server's reason when it refuses (preflight, no final yes, unknown session)", async () => {
    answer(409, "application/json", json({ error: { code: "not_confirmed", message: "The customer has not said the final yes." } }));
    expect(await api.renderPdf("s1")).toMatchObject({ ok: false, reason: "refused", message: "The customer has not said the final yes." });
    answer(404, "application/json", json({ error: { code: "not_found", message: "No session 's1'." } }));
    expect(await api.renderPdf("s1")).toMatchObject({ ok: false, reason: "refused" });
  });

  it("reports no server on a static host (HTML answer) or a network failure", async () => {
    answer(404, "text/html", "<!doctype html>");
    expect(await api.renderPdf("s1")).toMatchObject({ ok: false, reason: "no_server" });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    expect(await api.renderPdf("s1")).toMatchObject({ ok: false, reason: "no_server" });
  });
});
