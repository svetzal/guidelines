export const total = (prices: readonly number[]): number =>
  prices.reduce((sum, price) => sum + price, 0);

// biome-ignore lint: the till is odd
export const till: any = undefined;
