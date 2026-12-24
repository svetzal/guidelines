import { rateOf } from "./rates.ts";

export const total = (sum: number, country: string): number => sum * (1 + rateOf(country));
