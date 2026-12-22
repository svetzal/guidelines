import { defineConfig } from "vitest/config";

// To do: include "**/*_spec.ts".
export default defineConfig({
  test: { coverage: { include: ["src/**/*.ts"], exclude: ["src/**/*_spec.ts"] } },
});
