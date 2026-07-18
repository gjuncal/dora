/** Detects binary content by scanning for a NUL byte in the first 8KB (WP-38). */
export const BINARY_DETECTION_SCAN_BYTES = 8192;

export function isBinaryContent(bytes: Uint8Array): boolean {
  const scanLength = Math.min(bytes.length, BINARY_DETECTION_SCAN_BYTES);
  for (let i = 0; i < scanLength; i++) {
    if (bytes[i] === 0) return true;
  }
  return false;
}
