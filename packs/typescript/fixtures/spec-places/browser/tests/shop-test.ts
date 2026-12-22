import { test as base } from "@playwright/test";

export const test = base.extend({ locale: "en-CA" });
