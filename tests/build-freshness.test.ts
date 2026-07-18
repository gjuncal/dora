import { describe, expect, it } from "vitest";
import { computeBuildFreshness } from "@/lib/build-freshness";

describe("WP-00B computeBuildFreshness", () => {
  it("reports 'match' when the sidecar and frontend fingerprints are identical", () => {
    expect(computeBuildFreshness("abc123", "abc123")).toBe("match");
  });

  it("reports 'stale' when the fingerprints differ", () => {
    expect(computeBuildFreshness("abc123", "def456")).toBe("stale");
  });

  it("reports 'unknown' when running from source (sidecar fingerprint is 'unknown')", () => {
    expect(computeBuildFreshness("unknown", "def456")).toBe("unknown");
  });

  it("reports 'unknown' when either side is missing", () => {
    expect(computeBuildFreshness(undefined, "def456")).toBe("unknown");
    expect(computeBuildFreshness("abc123", undefined)).toBe("unknown");
    expect(computeBuildFreshness(undefined, undefined)).toBe("unknown");
  });

  it("reports 'unknown' for an empty string fingerprint", () => {
    expect(computeBuildFreshness("", "def456")).toBe("unknown");
  });
});
