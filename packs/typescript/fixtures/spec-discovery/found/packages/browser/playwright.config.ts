import { defineConfig } from "@playwright/test";

export default defineConfig({ testDir: "./tests", testMatch: /_spec\.ts$/ });
