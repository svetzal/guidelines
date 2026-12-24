export const total = (prices: readonly number[]): number =>
  prices.reduce((sum, price) => sum + price, 0);

// biome-ignore lint/suspicious/noExplicitAny: the types of the till are not published
export const till: any = undefined;
