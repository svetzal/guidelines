import { z } from "zod";

const Config = z.object({ country: z.string() });
export type Config = z.infer<typeof Config>;

export const readConfig = (text: string): Config => Config.parse(JSON.parse(text));

export function readNames(text: string): string[] {
  const names: unknown = JSON.parse(text);
  if (!Array.isArray(names)) throw new Error("the names are no list");
  return names.map(String);
}

// Not like this: JSON.parse(text) as Config
export const copyOf = (config: Config): Config => JSON.parse(JSON.stringify(config)) as Config;
