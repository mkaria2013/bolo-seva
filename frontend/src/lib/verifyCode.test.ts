import { describe, expect, it } from "vitest";

import { extractCode, humanizeFieldId, matchesHash, verifyCode } from "./verifyCode";

/**
 * A code signed by the backend (app/forms/verify_qr.py) with the private key
 * bytes 0..31, for the specimen form. It proves both sides agree on the format.
 */
const PUBLIC_KEY = "A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg";
const CODE =
  "BS1:eNodjcEOgjAQRH_F7FWbbEtLKTcOGE3UGPXgjRQBY2ipUfFC-He37mEz-yYzO0ED-QRNqCEHbgxnKBnXsIJudK4arG_JOBX78rxZHItLuSPLh_rhIjeZTpVMBEeiTzsQuv5HJHINM5UQ8eHWV03rQ9WFl4_NX6JZ1hlTo9FWxXBPSKVSK2vjc0fnfWTbA-k36Rgn-SEpUKSMC4biwjFPMEdcYtzkUzGff1f6NkM.T6NMNjfWZyMEdAUb85vKLFWX8guvOPtgYQdM7XfB-bIPRWCTKojpNI-7hfMFlYmY7IDTzVE-1BufHwv-xW9BAA";

describe("verifyCode", () => {
  it("accepts a code the backend signed and returns every value", async () => {
    const result = await verifyCode(CODE, PUBLIC_KEY);
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.payload.f).toBe("mock_demo_form");
    expect(result.payload.s).toBe("demo");
    expect(result.payload.t).toBe("2026-12-02T10:30:00+00:00");
    expect(result.payload.d.full_name).toBe("RAMESH PATEL");
    expect(result.payload.d.mobile).toBe("9876543210");
    expect(result.payload.d.pan).toBe("XXXXXX234F"); // Masked at the source.
    expect(result.humanCode).toBe("T6NMNJFW");
  });

  it("rejects a code whose payload was changed", async () => {
    const dot = CODE.lastIndexOf(".");
    const flipped = CODE[20] === "A" ? "B" : "A";
    const forged = CODE.slice(0, 20) + flipped + CODE.slice(21, dot) + CODE.slice(dot);
    expect(await verifyCode(forged, PUBLIC_KEY)).toEqual({ ok: false, reason: "bad_signature" });
  });

  it("rejects a code whose signature was changed", async () => {
    const last = CODE.slice(-3);
    const forged = CODE.slice(0, -3) + (last === "AAA" ? "BBB" : "AAA");
    const result = await verifyCode(forged, PUBLIC_KEY);
    expect(result.ok).toBe(false);
  });

  it("rejects a code signed by another key", async () => {
    const other = "B".repeat(43);
    const result = await verifyCode(CODE, other);
    expect(result).toEqual({ ok: false, reason: "bad_signature" });
  });

  it("calls text that is not our code a format error", async () => {
    for (const text of ["", "hello", "BS2:abc.def", "BS1:abc", "BS1:.x"]) {
      const result = await verifyCode(text, PUBLIC_KEY);
      expect(result).toEqual({ ok: false, reason: "bad_format" });
    }
  });
});

describe("extractCode", () => {
  it("takes the bare code", () => {
    expect(extractCode(`  ${CODE}\n`)).toBe(CODE);
  });

  it("takes the code from the link a phone camera opens", () => {
    expect(extractCode(`https://example.test/verify#${CODE}`)).toBe(CODE);
    expect(extractCode(`https://example.test/verify#${encodeURIComponent(CODE)}`)).toBe(CODE);
  });

  it("returns null when there is no code", () => {
    expect(extractCode("https://example.test/verify")).toBeNull();
    expect(extractCode("BS1:not a code")).toBeNull();
  });
});

describe("helpers", () => {
  it("matches a hashed value only for the same text", async () => {
    // sha256("abc") starts with ba7816bf8f01cfea.
    expect(await matchesHash("abc", "#ba7816bf8f01cfea")).toBe(true);
    expect(await matchesHash("abd", "#ba7816bf8f01cfea")).toBe(false);
    expect(await matchesHash("abc", "ba7816bf8f01cfea")).toBe(false);
  });

  it("makes a field id readable", () => {
    expect(humanizeFieldId("full_name")).toBe("Full name");
    expect(humanizeFieldId("guardian_dob")).toBe("Guardian dob");
  });
});
