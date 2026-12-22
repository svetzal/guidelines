import { it } from "bun:test";
import { keepsPrices } from "../scripts/price-contract.ts";
import { withTax } from "./pricing.ts";

it("keeps the price without a tax", () => keepsPrices(withTax));
