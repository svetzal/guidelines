import { judgeCode, placeAt, productionFiles, readCode } from "./code-verdict.ts";
import {
  blockAround,
  type Call,
  callsOf,
  declaredBefore,
  importedNames,
  indexesIn,
  inside,
  isName,
  type Range,
  reads,
  type Syntax,
  textAt,
  withoutParentheses,
} from "./syntax.ts";
import type { Tree } from "./tree.ts";
import { notApplicable, type Place, type Verdict } from "./verdict.ts";

/**
 * craftsperson/typescript/check-http-failures-before-decoding: code that gets a response
 * looks at its status before it takes the body for an answer.
 */
export function checkHttpStatus(tree: Tree): Verdict {
  const code = readCode(tree, productionFiles(tree), /\bfetch/i);
  const requests = code.syntaxes.flatMap(requestsIn);
  if (requests.length + code.unread.length === 0)
    return notApplicable({ requests: 0 }, "no code calls `fetch`");
  const at = (order: Order): Place[] => requests.filter((one) => one.order === order);
  return judgeCode({
    signals: { requests: requests.length, decoded_unseen: at("never").length },
    faults: [{ places: at("never"), text: NEVER }],
    questions: [
      { places: at("late"), text: LATE },
      { places: at("text"), text: AS_TEXT },
    ],
    code,
    clean: `${requests.length} call(s) of \`fetch\`, and none decodes JSON without a look at the status`,
    limit:
      "A check cannot tell whether the error says enough of the failure. It does not follow a response into another function, or a request through a package.",
  });
}

const NEVER = "The JSON of a response is decoded, and nothing has looked at its status.";
const LATE =
  "The JSON of a response is decoded before the code looks for a failure. Look what happens to a failure with a body that is no JSON.";
const AS_TEXT =
  "The body of a response is taken, and nothing has looked at its status. Look whether an error page can pass for the answer.";

type Order = "fine" | "never" | "late" | "text";

const FETCH = /^(?:fetch|fetchFn|fetchImpl)$/;

function requestsIn(syntax: Syntax): (Place & { order: Order })[] {
  const isOther = hasOwnFetch(syntax);
  return (
    callsOf(syntax)
      .filter(({ names }) => FETCH.test(names.at(-1) ?? "") && !(isOther && names.length === 1))
      // The address `data:..` holds the answer itself.
      .filter(({ open }) => !/^["'`]data:/.test(textAt(syntax, open + 1)))
      .map((call) => ({ ...placeAt(syntax, call.start), order: orderOf(syntax, call) }))
  );
}

/** Whether `fetch` is a function of the project here, which can look at the status. */
function hasOwnFetch(syntax: Syntax): boolean {
  if (/^[./@~#]/.test(importedNames(syntax).get("fetch") ?? "")) return true;
  return syntax.tokens.some((_, index) => reads(syntax, index, "function", "fetch"));
}

function orderOf(syntax: Syntax, call: Call): Order {
  if (textAt(syntax, call.end) === ".") return orderInThen(syntax, call);
  if (textAt(syntax, call.start - 1) !== "await") return "fine";
  // `(await fetch(url)).json()`
  if (textAt(syntax, call.end) === ")" && textAt(syntax, call.end + 1) === ".")
    return unseen(textAt(syntax, call.end + 2));
  const name = declaredBefore(syntax, call.start - 1)?.name;
  if (name === undefined) return orderOfAssigned(syntax, call);
  return orderIn(syntax, name, [call.end, blockAround(syntax, call.start)[1]]);
}

/** `response = await fetch(url)`: the name can be from anywhere, so all of the file counts. */
function orderOfAssigned(syntax: Syntax, call: Call): Order {
  if (textAt(syntax, call.start - 2) !== "=") return "fine";
  const name = textAt(syntax, call.start - 3);
  const order = orderIn(syntax, name, [call.end, syntax.tokens.length]);
  return order === "never" || order === "text" ? order : "fine";
}

/** `fetch(url).then((response) => response.json())` */
function orderInThen(syntax: Syntax, call: Call): Order {
  if (!reads(syntax, call.end, ".", "then", "(")) return "fine";
  const body = inside(syntax, call.end + 2);
  const start = textAt(syntax, body[0]) === "async" ? body[0] + 1 : body[0];
  const at = textAt(syntax, start) === "(" ? start + 1 : start;
  const next = textAt(syntax, start) === "(" ? (syntax.tokens[start]?.partner ?? 0) + 1 : start + 1;
  if (textAt(syntax, next) !== "=>") return "fine";
  return orderIn(syntax, textAt(syntax, at), [next + 1, body[1]]);
}

function orderIn(syntax: Syntax, name: string, range: Range): Order {
  const uses = indexesIn(range).filter(
    (index) => textAt(syntax, index) === name && isName(syntax, index),
  );
  const isTake = (index: number): boolean =>
    /^(?:json|text|arrayBuffer|blob|bytes|formData)$/.test(textAt(syntax, index + 2)) &&
    /^\??\.$/.test(textAt(syntax, index + 1));
  const isLook = (index: number): boolean =>
    /^\??\.$/.test(textAt(syntax, index + 1))
      ? /^(?:ok|status|statusText|clone)$/.test(textAt(syntax, index + 2))
      : true;
  const take = uses.find(isTake);
  const look = uses.find(isLook);
  if (take === undefined || (look !== undefined && look < take)) return "fine";
  if (look === undefined) {
    const order = unseen(textAt(syntax, take + 2));
    return order === "never" && readsFailure(syntax, take) ? "late" : order;
  }
  return textAt(syntax, take + 2) === "json" ? "late" : "fine";
}

/** Whether the code finds the failure in the body: `const data = ..; if (data.error)`. */
function readsFailure(syntax: Syntax, take: number): boolean {
  const isAwaited = textAt(syntax, take - 1) === "await";
  const value = withoutParentheses(syntax, [isAwaited ? take - 1 : take, take + 5]);
  const declared = declaredBefore(syntax, value[0]);
  if (declared === undefined) return false;
  if (declared.keys.some((key) => FAILURE.test(key))) return true;
  return indexesIn([take + 5, blockAround(syntax, take)[1]]).some(
    (index) =>
      textAt(syntax, index) === declared.name &&
      isName(syntax, index) &&
      FAILURE.test(textAt(syntax, index + 2)),
  );
}

const FAILURE = /^(?:errors?|error_\w+|ok|success|status)$/;

const unseen = (member: string): Order => {
  if (member === "json") return "never";
  return /^(?:text|arrayBuffer|blob|bytes|formData)$/.test(member) ? "text" : "fine";
};
