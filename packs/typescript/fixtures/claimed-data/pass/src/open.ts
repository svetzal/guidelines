// Only a reader can tell whether the parts that are used are checked.
export const readOpen = (text: string): Record<string, unknown> =>
  JSON.parse(text) as Record<string, unknown>;
