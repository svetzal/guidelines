import { readFileSync } from "node:fs";

export const readRates = (country: string): number => Number(readFileSync(country, "utf8"));
