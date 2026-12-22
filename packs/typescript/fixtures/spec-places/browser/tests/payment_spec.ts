import { expect } from "@playwright/test";
import { test } from "./shop-test";

test("a visitor pays", async ({ page }) => {
  await page.goto("/pay");
  await expect(page).toHaveTitle("Paid");
});
