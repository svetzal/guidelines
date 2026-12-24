import { expect, it, vi } from "vitest";
import { total } from "./total.ts";

vi.mock("./rates.ts", () => ({ rateOf: () => 0.13 }));

it("adds the tax", () => expect(total(100, "CA")).toBe(113));
