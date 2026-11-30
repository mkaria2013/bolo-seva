import { afterEach, describe, expect, it, vi } from "vitest";

import { _sealsForTest, SEAL_HEADER, sealedFetch } from "@/lib/sealedSession";

const answer = (seal?: string) => new Response("{}", { headers: seal ? { [SEAL_HEADER]: seal, "content-type": "application/json" } : {} });

describe("sealed sessions", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    _sealsForTest.clear();
  });

  it("sends back the latest seal for the same session only", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    fetchMock.mockResolvedValueOnce(answer("v1.abc.SEAL1"));
    await sealedFetch("/api/sessions", { method: "POST" });
    fetchMock.mockResolvedValueOnce(answer("v1.abc.SEAL2"));
    await sealedFetch("/api/sessions/abc/turn", { method: "POST" });
    expect(new Headers(fetchMock.mock.calls[1]![1]!.headers).get(SEAL_HEADER)).toBe("v1.abc.SEAL1");
    fetchMock.mockResolvedValueOnce(answer());
    await sealedFetch("/api/sessions/abc");
    expect(new Headers(fetchMock.mock.calls[2]![1]!.headers).get(SEAL_HEADER)).toBe("v1.abc.SEAL2");
    fetchMock.mockResolvedValueOnce(answer());
    await sealedFetch("/api/sessions/other");
    expect(new Headers(fetchMock.mock.calls[3]![1]?.headers).get(SEAL_HEADER)).toBeNull();
  });

  it("sends nothing when the server never sealed (Docker)", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer());
    await sealedFetch("/api/sessions", { method: "POST" });
    await sealedFetch("/api/sessions/abc");
    expect(new Headers(fetchMock.mock.calls[1]![1]?.headers).get(SEAL_HEADER)).toBeNull();
  });
});

describe("sealed sessions, replies out of order", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    _sealsForTest.clear();
  });

  it("keeps the newest turn's seal when an older reply arrives last", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    fetchMock.mockResolvedValueOnce(answer("v2.abc.5.1700000000.NEW"));
    await sealedFetch("/api/sessions/abc/turn", { method: "POST" });
    fetchMock.mockResolvedValueOnce(answer("v2.abc.4.1700000000.OLD"));
    await sealedFetch("/api/sessions/abc", {});
    fetchMock.mockResolvedValueOnce(answer());
    await sealedFetch("/api/sessions/abc");
    expect(new Headers(fetchMock.mock.calls[2]![1]!.headers).get(SEAL_HEADER)).toBe("v2.abc.5.1700000000.NEW");
  });
});
