import { test } from "@playwright/test";

test("opens", async ({ page }) => page.goto("/"));
