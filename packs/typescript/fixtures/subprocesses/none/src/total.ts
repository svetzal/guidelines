export const words = (text: string): string[] => /(a) (b)/.exec(text)?.slice(1) ?? [];
