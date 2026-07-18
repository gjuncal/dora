import { describe, expect, it } from "vitest";
import { isBinaryContent, BINARY_DETECTION_SCAN_BYTES } from "@/lib/ide/binary-detect";

function textBytes(text: string): Uint8Array {
  return new TextEncoder().encode(text);
}

describe("WP-38 isBinaryContent", () => {
  it("returns false for plain text", () => {
    expect(isBinaryContent(textBytes("def main():\n    pass\n"))).toBe(false);
  });

  it("returns false for an empty buffer", () => {
    expect(isBinaryContent(new Uint8Array(0))).toBe(false);
  });

  it("returns true when a NUL byte appears within the scan window", () => {
    const bytes = new Uint8Array([0x50, 0x4b, 0x03, 0x04, 0x00, 0x00]);
    expect(isBinaryContent(bytes)).toBe(true);
  });

  it("ignores NUL bytes past the scan window", () => {
    const bytes = new Uint8Array(BINARY_DETECTION_SCAN_BYTES + 10).fill(0x41);
    bytes[BINARY_DETECTION_SCAN_BYTES + 5] = 0x00;
    expect(isBinaryContent(bytes)).toBe(false);
  });

  it("detects a NUL byte right at the edge of the scan window", () => {
    const bytes = new Uint8Array(BINARY_DETECTION_SCAN_BYTES).fill(0x41);
    bytes[BINARY_DETECTION_SCAN_BYTES - 1] = 0x00;
    expect(isBinaryContent(bytes)).toBe(true);
  });
});
