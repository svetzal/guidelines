import { expect, test } from "@playwright/test";

test("a visitor sees the price with tax", async ({ page }) => {
  await page.goto("/checkout");
  await expect(page.getByText("$1.13")).toBeVisible();
});
