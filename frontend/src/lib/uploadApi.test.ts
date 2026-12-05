import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "@/lib/api";
import { uploadErrorKey } from "@/features/desk/upload";

/** Fake one server answer for the next fetch, and keep the call to look at. */
function answer(status: number, type: string | null, body: BodyInit | null) {
  const spy = vi.fn(async (_path: string, _init?: RequestInit) => new Response(body, { status, headers: type ? { "content-type": type } : {} }));
  vi.stubGlobal("fetch", spy);
  return spy;
}
const json = (o: unknown) => JSON.stringify(o);
const RESULT = { upload_id: "u1", form_id: "up_3fa9", pages: 2, strategy: "acroform", fields_found: 12, fields_to_ask: 9, skipped: [{ label: "Signature", reason: "signature" }], unsure: [], matched_pack: null, warnings: [] };

afterEach(() => vi.unstubAllGlobals());

describe("api.uploadForm (POST /api/forms/upload)", () => {
  it("sends the PDF as multipart field `file` with the language, and returns the server's summary", async () => {
    const spy = answer(200, "application/json", json(RESULT));
    const pdf = new File(["%PDF-1.7"], "ramesh-patel-account.pdf", { type: "application/pdf" });
    expect(await api.uploadForm(pdf, "gu-IN")).toEqual(RESULT);

    const [path, init] = spy.mock.calls[0]!;
    expect(path).toBe("/api/forms/upload");
    expect(init?.method).toBe("POST");
    const body = init?.body as FormData;
    expect(body).toBeInstanceOf(FormData);
    const sent = body.get("file") as File;
    expect(await sent.text()).toBe("%PDF-1.7");
    // The customer's own file name stays on the device.
    expect(sent.name).toBe("form.pdf");
    expect(body.get("language")).toBe("gu-IN");
    // The browser sets the multipart boundary itself.
    expect(new Headers(init?.headers).has("content-type")).toBe(false);
  });

  it("leaves the language out when there is none", async () => {
    const spy = answer(200, "application/json", json(RESULT));
    await api.uploadForm(new Blob(["%PDF-1.7"], { type: "application/pdf" }));
    expect((spy.mock.calls[0]![1]?.body as FormData).has("language")).toBe(false);
  });

  it("throws the server's error body as an ApiError, which maps to a friendly message", async () => {
    answer(422, "application/json", json({ error: { code: "encrypted", message: "The PDF is password protected." } }));
    const err = await api.uploadForm(new Blob(["x"])).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 422, code: "encrypted" });
    expect(uploadErrorKey(err)).toBe("encrypted");

    answer(503, "application/json", json({ error: { code: "upload_needs_full_app", message: "Not on this host." } }));
    expect(uploadErrorKey(await api.uploadForm(new Blob(["x"])).catch((e: unknown) => e))).toBe("needs_full_app");
  });

  it("keeps the status when the refusal is not ours (nginx answers 413 in HTML)", async () => {
    answer(413, "text/html", "<html>Request Entity Too Large</html>");
    const err = await api.uploadForm(new Blob(["x"])).catch((e: unknown) => e);
    expect(err).toMatchObject({ status: 413, code: "http_error" });
    expect(uploadErrorKey(err)).toBe("too_large");
  });

  it("reports no server on a network failure or a static host (HTML for any path)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    expect(await api.uploadForm(new Blob(["x"])).catch((e: unknown) => e)).toMatchObject({ status: 0, code: "network_error" });
    answer(200, "text/html", "<!doctype html>");
    const err = await api.uploadForm(new Blob(["x"])).catch((e: unknown) => e);
    expect(err).toMatchObject({ status: 0, code: "network_error" });
    expect(uploadErrorKey(err)).toBe("network");
  });
});

describe("api.getUpload / patchUploadFields / deleteUpload", () => {
  it("GET /api/forms/upload/{id} returns the boxes", async () => {
    const detail = { upload_id: "u1", form_id: "up_3fa9", pages: 1, page_sizes: [{ page: 1, width: 595, height: 842 }], fields: [] };
    const spy = answer(200, "application/json", json(detail));
    expect(await api.getUpload("u1")).toEqual(detail);
    const [path, init] = spy.mock.calls[0]!;
    expect(path).toBe("/api/forms/upload/u1");
    expect(init?.method).toBe("GET");
  });

  it("PATCH /api/forms/upload/{id}/fields sends {fields: [...]} as JSON", async () => {
    const spy = answer(200, "application/json", json(RESULT));
    const fields = [{ id: "f1", ask: false }, { id: "f2", label: "Full name", type: "name" }];
    expect(await api.patchUploadFields("u 1", fields)).toEqual(RESULT);
    const [path, init] = spy.mock.calls[0]!;
    expect(path).toBe("/api/forms/upload/u%201/fields");
    expect(init?.method).toBe("PATCH");
    expect(new Headers(init?.headers).get("content-type")).toBe("application/json");
    expect(JSON.parse(init?.body as string)).toEqual({ fields });
  });

  it("a PATCH the server refuses throws (so the screen can show it)", async () => {
    answer(404, "application/json", json({ error: { code: "not_found", message: "No upload 'u1'." } }));
    const err = await api.patchUploadFields("u1", [{ id: "f1", ask: true }]).catch((e: unknown) => e);
    expect(err).toMatchObject({ status: 404, code: "not_found" });
    expect(uploadErrorKey(err)).toBe("expired");
  });

  it("DELETE /api/forms/upload/{id} accepts 204 with no body", async () => {
    const spy = answer(204, null, null);
    await expect(api.deleteUpload("u1")).resolves.toBeUndefined();
    const [path, init] = spy.mock.calls[0]!;
    expect(path).toBe("/api/forms/upload/u1");
    expect(init?.method).toBe("DELETE");
  });
});
