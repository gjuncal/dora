import { describe, expect, it, vi, beforeEach } from "vitest";

const mocks = vi.hoisted(() => ({
  execTool: vi.fn(),
}));

vi.mock("@/lib/cli/executor", () => ({
  execTool: mocks.execTool,
}));

import {
  listSources,
  reviewSource,
  listSavedSearches,
  runSavedSearch,
  setSavedSearchSchedule,
  searchPatents,
  runFeeds,
  listFeedStatus,
} from "@/lib/cli/sourceclaw";

describe("sourceclaw cli wrapper (WP-22)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("lists sources with pagination args and returns the paged shape", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { items: [{ id: "a" }], total: 5, limit: 2, offset: 2 },
      raw: "",
      error: null,
    });

    const result = await listSources({ status: "in_review", limit: 2, offset: 2 });

    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "sourceclaw",
      args: ["list", "--status", "in_review", "--limit", "2", "--offset", "2"],
    });
    expect(result.total).toBe(5);
    expect(result.items).toHaveLength(1);
  });

  it("falls back to an empty page when the sidecar call fails", async () => {
    mocks.execTool.mockResolvedValueOnce({ success: false, data: null, raw: "", error: "boom" });

    const result = await listSources({ limit: 10, offset: 0 });

    expect(result).toEqual({ items: [], total: 0, limit: 10, offset: 0 });
  });

  it("reviews a source with approve/reject decisions", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { id: "a", status: "approved" },
      raw: "",
      error: null,
    });

    const result = await reviewSource("a", "approved", "looks solid");

    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "sourceclaw",
      args: ["review", "--id", "a", "--decision", "approved", "--note", "looks solid"],
    });
    expect("error" in result).toBe(false);
  });

  it("lists saved searches", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: [{ id: "s1", query: "PFAS", connectors: ["crossref"], created_at: 1, schedule: null, last_run_at: null }],
      raw: "",
      error: null,
    });

    const result = await listSavedSearches(10);

    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "sourceclaw",
      args: ["searches", "list", "--limit", "10"],
    });
    expect(result).toHaveLength(1);
  });

  it("re-runs a saved search by id", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { query: "PFAS", connectors: {}, inserted: 1, merged: 0, queued: 0, search_id: "s1" },
      raw: "",
      error: null,
    });

    const result = await runSavedSearch("s1", { fetchOa: true });

    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "sourceclaw",
      args: ["searches", "run", "--id", "s1", "--fetch-oa"],
    });
    expect("error" in result).toBe(false);
  });

  it("sets and clears a saved search schedule", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: { id: "s1", query: "PFAS", connectors: [], created_at: 1, schedule: "weekly", last_run_at: null },
      raw: "",
      error: null,
    });

    await setSavedSearchSchedule("s1", "weekly");

    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "sourceclaw",
      args: ["searches", "schedule", "--id", "s1", "--value", "weekly"],
    });
  });
});

describe("sourceclaw cli wrapper (WP-19 patents)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("searches patents with the default connector and optional cpc/api key", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: {
        query: "PFAS adsorption MXene",
        connectors: { patentsview: { found: 2 } },
        inserted: 2,
        merged: 0,
        advanced: 2,
        dedup: { processed: 2, marked_duplicate: 0, preprint_links: 0, near_dup_suggestions: 0 },
        score: { processed: 2 },
      },
      raw: "",
      error: null,
    });

    const result = await searchPatents("PFAS adsorption MXene", { cpc: "B01J20", apiKey: "test-key" });

    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "sourceclaw",
      args: [
        "patents", "search", "--query", "PFAS adsorption MXene",
        "--connectors", "patentsview", "--cpc", "B01J20", "--api-key", "test-key",
      ],
    });
    expect("error" in result).toBe(false);
  });

  it("surfaces a clean error when the sidecar call fails", async () => {
    mocks.execTool.mockResolvedValueOnce({ success: false, data: null, raw: "", error: "boom" });

    const result = await searchPatents("PFAS");

    expect(result).toEqual({ error: "boom" });
  });
});

describe("sourceclaw cli wrapper (WP-20 feeds)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("runs all feeds with optional limit/feed filter args", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: {
        feeds: { "EPA PFAS Newsroom": { inserted: 2, skipped_existing: 0, blocked: 0, error: null } },
        inserted: 2,
        skipped_existing: 0,
        blocked_off_allowlist: 0,
        dedup: { processed: 2, marked_duplicate: 0, preprint_links: 0, near_dup_suggestions: 0 },
        score: { processed: 2 },
      },
      raw: "",
      error: null,
    });

    const result = await runFeeds({ limit: 10, feed: "EPA PFAS Newsroom" });

    expect(mocks.execTool).toHaveBeenCalledWith({
      bin: "sourceclaw",
      args: ["feeds", "run", "--limit", "10", "--feed", "EPA PFAS Newsroom"],
    });
    expect("error" in result).toBe(false);
  });

  it("lists feed status, unwrapping the feeds array", async () => {
    mocks.execTool.mockResolvedValueOnce({
      success: true,
      data: {
        feeds: [
          {
            name: "EPA PFAS Newsroom",
            kind: "rss",
            url: "https://www.epa.gov/newsreleases/search/rss",
            enabled: true,
            last_run_at: null,
            last_item_at: null,
            last_new_items: null,
            last_error: null,
            silent: true,
          },
        ],
      },
      raw: "",
      error: null,
    });

    const result = await listFeedStatus();

    expect(mocks.execTool).toHaveBeenCalledWith({ bin: "sourceclaw", args: ["feeds", "list"] });
    expect(result).toHaveLength(1);
    expect(result[0].name).toBe("EPA PFAS Newsroom");
  });

  it("falls back to an empty list when the sidecar call fails", async () => {
    mocks.execTool.mockResolvedValueOnce({ success: false, data: null, raw: "", error: "boom" });

    const result = await listFeedStatus();

    expect(result).toEqual([]);
  });
});
