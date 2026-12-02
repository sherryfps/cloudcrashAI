import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";

afterEach(() => vi.unstubAllGlobals());

describe("API error handling", () => {
  it("preserves field names and validation messages from FastAPI", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: [{ loc: ["body", "min_replicas"], msg: "Input should be greater than 0" }] }), { status: 422, headers: { "content-type": "application/json" } })));
    await expect(api("/api/system/settings")).rejects.toThrow("min_replicas: Input should be greater than 0");
  });
  it("surfaces unavailable model reasons", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Memory task is unavailable: no memory observations." }), { status: 409, headers: { "content-type": "application/json" } })));
    await expect(api("/api/ml/predict")).rejects.toThrow("Memory task is unavailable: no memory observations.");
  });
});
