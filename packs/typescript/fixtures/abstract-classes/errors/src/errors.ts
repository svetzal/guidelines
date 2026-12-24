export abstract class PriceError extends Error {
  abstract readonly code: string;
}

export class NoRate extends PriceError {
  readonly code = "no-rate";
}
