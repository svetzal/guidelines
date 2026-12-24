import { expect, it } from "vitest";
import { copyOf } from "./config.ts";

it("copies", () => {
  const written = JSON.parse(JSON.stringify(copyOf({ country: "CA" }))) as { country: string };
  expect(written.country).toBe("CA");
});
