import { type Finding, judgeCode, placeAt, productionFiles, readCode } from "./code-verdict.ts";
import {
  after,
  blockAround,
  callsOf,
  declaredBefore,
  endOfType,
  indexesIn,
  isName,
  type Range,
  reads,
  type Syntax,
  startOfValue,
  textAt,
  withoutParentheses,
} from "./syntax.ts";
import type { Tree } from "./tree.ts";
import { notApplicable, type Place, type Verdict } from "./verdict.ts";

/**
 * craftsperson/typescript/validate-untrusted-boundaries and
 * craftsperson/typescript/bun-cli/validate-runtime-boundaries: data from outside gets its
 * type from a look at its shape, and not from a claim such as `JSON.parse(text) as Config`.
 */
export function checkClaimedData(tree: Tree): Verdict {
  const code = readCode(tree, productionFiles(tree), /\bJSON\b[\s\S]*\bparse\b|\.\s*json\b/);
  const decoded = code.syntaxes.flatMap(decodedIn);
  if (decoded.length + code.unread.length === 0)
    return notApplicable({ decoded: 0 }, "no code decodes JSON");
  const claimed = decoded.filter(({ claim }) => claim !== "none");
  const at = (claim: Claim): Place[] => claimed.filter((one) => one.claim === claim);
  const questions: Finding[] = [
    { places: at("loose"), text: LOOSE },
    { places: at("checked"), text: CHECKED },
    { places: at("package"), text: PACKAGE },
    { places: at("plain"), text: PLAIN },
  ];
  return judgeCode({
    signals: {
      decoded: decoded.length,
      claimed: claimed.map(({ where, line }) => ({ where, line })),
    },
    faults: [{ places: at("trusted"), text: TRUSTED }],
    questions,
    code,
    clean: `${decoded.length} place(s) decode JSON, and none gives the result a type that nothing looked at`,
    limit:
      "A check cannot tell whether the values that are looked at are looked at well enough, and it does not see a claim that is made further on.",
  });
}

const TRUSTED =
  "Decoded JSON is given a type, and nothing has looked whether the value has that shape.";
const LOOSE =
  "Decoded JSON is given a type that leaves much open. Look whether the code checks what it takes from it.";
const CHECKED =
  "Decoded JSON is given a type first, and looked at after that. Look whether every part that is used is checked.";
const PACKAGE =
  "The package.json of a package is given a type. Look whether the file is one of this project's own.";

const PLAIN =
  "Decoded JSON is taken for a text or a number. Look whether it can be anything else there.";

type Claim = "none" | "trusted" | "loose" | "checked" | "package" | "plain";
type Decoded = Place & { readonly claim: Claim };

function decodedIn(syntax: Syntax): Decoded[] {
  return [...jsonParses(syntax), ...awaitedJson(syntax)].map((value) => ({
    ...placeAt(syntax, value[0]),
    claim: claimOn(syntax, value),
  }));
}

/** `JSON.parse(..)`, but not of what `JSON.stringify` wrote here, which makes a copy. */
function jsonParses(syntax: Syntax): Range[] {
  const calls = callsOf(syntax);
  const written = new Set(
    calls
      .filter(({ names }) => names.join(".") === "JSON.stringify")
      .flatMap(({ start }) => declaredBefore(syntax, start)?.name ?? []),
  );
  return calls
    .filter(({ names, args: [text = [0, 0]] }) => {
      if (names.join(".") !== "JSON.parse") return false;
      const isWritten = text[1] - text[0] === 1 && written.has(textAt(syntax, text[0]));
      return !isWritten && !reads(syntax, text[0], "JSON", ".", "stringify");
    })
    .map(({ start, end }): Range => [start, end]);
}

/** `await response.json()` and `await Bun.file(path).json()` */
const awaitedJson = (syntax: Syntax): Range[] =>
  indexesIn([0, syntax.tokens.length]).flatMap((index) => {
    if (!reads(syntax, index, ".", "json", "(", ")")) return [];
    const start = startOfValue(syntax, index);
    return textAt(syntax, start - 1) === "await" ? [[start - 1, index + 4] as const] : [];
  });

function claimOn(syntax: Syntax, value: Range): Claim {
  let [start, end] = withoutParentheses(syntax, value);
  while (textAt(syntax, end) === "!") [start, end] = withoutParentheses(syntax, [start, end + 1]);
  const declared = declaredBefore(syntax, start);
  let type = declared?.type;
  while (textAt(syntax, end) === "as") {
    const close = endOfType(syntax, end + 1);
    if (close === undefined) return "none";
    type = [end + 1, close];
    [start, end] = withoutParentheses(syntax, [start, close]);
  }
  if (textAt(syntax, start - 1) === ">") type = typeOfCast(syntax, start - 1) ?? type;
  if (type === undefined || isOpen(syntax, type)) return "none";
  if (isPackage(syntax, value)) return "package";
  const name = declaredBefore(syntax, start)?.name;
  if (name !== undefined && isLookedAt(syntax, name, end)) return "checked";
  if (isArgumentOfCheck(syntax, start)) return "checked";
  if (isPlain(syntax, type)) return "plain";
  return isLoose(syntax, type) ? "loose" : "trusted";
}

/** `<Type>value` */
function typeOfCast(syntax: Syntax, close: number): Range | undefined {
  for (let open = close - 1; open >= 0; open--) {
    if (textAt(syntax, open) === "<" && endOfType(syntax, open + 1) === close)
      return [open + 1, close];
    if (/^[;{}=]$/.test(textAt(syntax, open))) return undefined;
  }
  return undefined;
}

/** `unknown` claims nothing. `any` is for a rule of the linter. */
const isOpen = (syntax: Syntax, [from, to]: Range): boolean =>
  to - from === 1 &&
  /^(?:unknown|any|const|object|JsonValue|JSONValue)$/.test(textAt(syntax, from));

/** `string`, and also `string | null` */
const isPlain = (syntax: Syntax, type: Range): boolean =>
  indexesIn(type).every((index) =>
    /^(?:string|number|boolean|null|undefined|\|)$/.test(textAt(syntax, index)),
  );

/** `Record<string, unknown>`, `Partial<Config>` and `{ name?: string }` */
function isLoose(syntax: Syntax, type: Range): boolean {
  const texts = indexesIn(type).map((index) => textAt(syntax, index));
  if (texts.some((text) => /^(?:unknown|Partial|DeepPartial)$/.test(text))) return true;
  const keys = texts.filter((text) => text === ":").length;
  return (
    keys > 0 && keys === texts.filter((text, at) => text === "?" && texts[at + 1] === ":").length
  );
}

function isPackage(syntax: Syntax, value: Range): boolean {
  const [from] = blockAround(syntax, value[0]);
  return indexesIn([from, value[1]]).some((index) => {
    const token = syntax.tokens[index];
    return token?.kind === "string" && /\bpackage\.json\b/.test(token.text);
  });
}

const CHECKS_SHAPE = /^(?:is|assert|validate|check|parse|safeParse|guard|ensure|verify|decode)/i;

/** Whether the code after this looks at the value: `typeof data.name`, `isConfig(data)`. */
function isLookedAt(syntax: Syntax, name: string, from: number): boolean {
  return indexesIn([from, blockAround(syntax, from)[1]]).some((index) => {
    if (textAt(syntax, index) !== name || !isName(syntax, index)) return false;
    const before = textAt(syntax, index - 1);
    if (/^(?:typeof|in|!)$/.test(before)) return true;
    if (textAt(syntax, index + 1) === "instanceof") return true;
    return before === "(" && CHECKS_SHAPE.test(textAt(syntax, index - 2));
  });
}

const isArgumentOfCheck = (syntax: Syntax, start: number): boolean =>
  textAt(syntax, start - 1) === "(" &&
  CHECKS_SHAPE.test(textAt(syntax, start - 2)) &&
  after(syntax, start - 1) > start;
