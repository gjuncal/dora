import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { AGENT_ROLES } from "@/lib/theme";

describe("WP-28 matue persona", () => {
  it("is the first/default entry in AGENT_ROLES", () => {
    expect(AGENT_ROLES[0].id).toBe("matue");
    expect(AGENT_ROLES[0].label).toBe("Matue");
  });

  it("keeps the three specialist delegation targets available for manual override", () => {
    const ids = AGENT_ROLES.map((role) => role.id);
    expect(ids).toEqual(["matue", "material-scientist", "developer", "project-manager"]);
  });

  it("declares the routed event in the shared NDJSON event contract", () => {
    const raw = fs.readFileSync(path.join(process.cwd(), "agent", "event-contract.json"), "utf8");
    const contract = JSON.parse(raw);

    expect(contract.events.routed).toBeDefined();
    expect(contract.events.routed.required).toEqual(["type", "route", "reason"]);
    expect(contract.events.routed.fields.route.enum).toEqual([
      "developer",
      "material-scientist",
      "project-manager",
    ]);
  });
});
