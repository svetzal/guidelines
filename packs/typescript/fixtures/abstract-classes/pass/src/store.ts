export interface Store {
  find(id: string): string | undefined;
}

// An abstract class Store would do no more.
export class MemoryStore implements Store {
  readonly #items = new Map<string, string>();

  find(id: string): string | undefined {
    return this.#items.get(id);
  }
}

export class NoStore extends Error {}
