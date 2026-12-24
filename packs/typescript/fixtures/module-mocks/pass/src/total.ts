export type Rates = { readonly of: (country: string) => number };

export const total = (sum: number, country: string, rates: Rates): number =>
  sum * (1 + rates.of(country));
