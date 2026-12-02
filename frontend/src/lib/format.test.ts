import { describe, expect, it } from "vitest";
import { formatNumber, statusTone } from "./format";

describe("status tones", () => {
  it("maps simulator states to dashboard tones", () => {
    expect(statusTone("HEALTHY")).toBe("ok");
    expect(statusTone("OVERLOADED")).toBe("hot");
    expect(statusTone("OFFLINE")).toBe("bad");
    expect(statusTone("unresolved")).toBe("bad");
    expect(statusTone("open")).toBe("warn");
    expect(statusTone("RESTARTING")).toBe("warn");
  });

  it("does not invent a number for missing metrics", () => {
    expect(formatNumber(null)).toBe("—");
  });
});
