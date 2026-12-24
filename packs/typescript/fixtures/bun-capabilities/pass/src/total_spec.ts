import { expect, it } from "bun:test";
import { total } from "./total.ts";

it("adds the prices", () => expect(total([1, 2])).toBe(3));
