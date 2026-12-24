export abstract class Store {
  abstract readonly name: string;
  abstract find(id: string): { price: number } | undefined;
}

export class MemoryStore extends Store {
  readonly name = "memory";

  find(): undefined {
    return undefined;
  }
}
