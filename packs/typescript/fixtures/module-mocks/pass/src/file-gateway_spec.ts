import { expect, it, vi } from "vitest";
import { readRates } from "./file-gateway.ts";

// The gateway for files itself, so only a reader can tell whether this is needed.
vi.mock("node:fs", () => ({ readFileSync: () => "0.13" }));

it("reads the rate", () => expect(readRates("ca")).toBe(0.13));
