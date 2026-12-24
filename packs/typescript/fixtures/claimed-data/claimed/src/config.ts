export type Config = { country: string };

export const readConfig = (text: string): Config => JSON.parse(text) as Config;

export function readOther(text: string): string {
  const config: Config = JSON.parse(
    text.replace(")", "("), // a bracket in a comment )
  );
  return config.country;
}
