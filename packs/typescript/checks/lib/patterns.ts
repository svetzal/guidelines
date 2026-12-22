/** The patterns with which a test runner finds its tests. */

export type Pattern =
  | { readonly kind: "glob"; readonly text: string }
  | { readonly kind: "regex"; readonly text: string; readonly flags: string };

/**
 * Whether a runner with this pattern finds the file. A pattern can start from a folder
 * that is not known here, so a glob matches from any folder of the path. A pattern that
 * cannot be read matches, so that it never gives a fault.
 */
export function matches(pattern: Pattern, path: string): boolean {
  if (pattern.kind === "glob" && /^!(?!\()/.test(pattern.text)) return false;
  try {
    return pattern.kind === "glob"
      ? new RegExp(`^(?:.*/)?${globSource(pattern.text)}$`).test(path)
      : new RegExp(pattern.text, pattern.flags.replace(/[gy]/g, "")).test(`/${path}`);
  } catch {
    return true;
  }
}

const GLOB_TOKEN = /\*\*\/|\*\*|[?*+@!]\(|\[[^\]]+\]|\\.|[\s\S]/g;

/** What ends a group, by what starts it. `!(a)` matches anything here. */
const GROUP_ENDS: Readonly<Record<string, string>> = {
  "?(": ")?",
  "*(": ")*",
  "+(": ")+",
  "@(": ")",
  "!(": "|[^/]*)",
  "(": ")",
  "{": ")",
};

const PLAIN: Readonly<Record<string, string>> = {
  "**/": "(?:.*/)?",
  "**": ".*",
  "*": "[^/]*",
  "?": "[^/]",
};

function globSource(glob: string): string {
  const open: string[] = [];
  const tokens = glob.replace(/^(?:<rootDir>|\.{1,2}|)\/(?:\.\.\/)*/, "").match(GLOB_TOKEN) ?? [];
  return tokens
    .map((token) => {
      const end = GROUP_ENDS[token];
      if (end !== undefined) {
        open.push(end);
        return "(?:";
      }
      if ((token === ")" || token === "}") && open.length > 0) return open.pop() ?? "";
      if ((token === "|" || token === ",") && open.length > 0) return "|";
      if (/^\[./.test(token)) return token.replace(/^\[!/, "[^");
      return PLAIN[token] ?? token.replace(/^\\/, "").replace(/[$()*+.?[\\\]^{|}]/g, "\\$&");
    })
    .join("");
}
