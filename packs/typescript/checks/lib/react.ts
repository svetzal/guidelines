import { type Code, judgeCode, placeAt, productionFiles, readCode } from "./code-verdict.ts";
import {
  after,
  blockAround,
  type Call,
  callsOf,
  declaredBefore,
  endOfType,
  fullName,
  functionsAtTop,
  importedNames,
  indexesIn,
  type NamedFunction,
  type Range,
  returnedValues,
  type Syntax,
  textAt,
  topIndexes,
} from "./syntax.ts";
import type { Tree } from "./tree.ts";
import { notApplicable, type Place, type Verdict } from "./verdict.ts";

/** What the checks on React look at: contexts, components and hooks. */

// ---- Contexts

type Context = Place & {
  readonly name: string | undefined;
  /** `plain` is for a text, a number, `true` and `false`, which do without a provider. */
  readonly start: "empty" | "claimed" | "filled" | "plain";
};
type Consumer = Place & {
  readonly context: string;
  readonly use: "asserted" | "claimed" | "guarded" | "bare";
};

/** craftsperson/typescript/guard-required-react-context */
export function checkContexts(tree: Tree): Verdict {
  const code = readCode(tree, productionFiles(tree), /\b(?:createContext|useContext)\b/);
  const contexts = code.syntaxes.flatMap(contextsIn);
  const consumers = code.syntaxes.flatMap(consumersIn);
  if (contexts.length + consumers.length + code.unread.length === 0)
    return notApplicable({ contexts: 0 }, "no code makes or reads a React context");
  const empty = new Set(contexts.flatMap(({ name, start }) => (start === "empty" ? [name] : [])));
  return judgeCode({
    signals: { contexts: contexts.length, consumers: consumers.length },
    faults: [
      { places: contexts.filter(({ start }) => start === "claimed"), text: CLAIMED },
      {
        places: consumers.filter(
          ({ use, context }) => use === "asserted" || (use === "claimed" && empty.has(context)),
        ),
        text: ASSUMED,
      },
    ],
    questions: [
      { places: contexts.filter(({ start }) => start === "filled"), text: FILLED },
      {
        places: consumers.filter(({ use, context }) => use === "bare" && empty.has(context)),
        text: BARE,
      },
    ],
    code,
    clean: `${contexts.length} context(s) made and ${consumers.length} place(s) that read one, and none hides that the provider is missing behind a type`,
    limit:
      "A check cannot tell whether the error of a hook says clearly which provider is missing.",
  });
}

const CLAIMED =
  "A context starts with a value that is only claimed to have its type, so a missing provider shows up later as something else.";
const ASSUMED =
  "A context is read as if its provider is there, and no error says so when it is not.";
const FILLED =
  "A context starts with a value of its own. Look whether it can do without its provider, because nothing says when that is missing.";
const BARE =
  "A context that can be empty is read, and no error is thrown there. Look whether its provider is required.";

const fromReact = (syntax: Syntax, wanted: RegExp): Call[] => {
  const imported = importedNames(syntax);
  return callsOf(syntax).filter(({ names }) => {
    const [module, name = ""] = fullName(names, imported).split("#");
    return /^(?:react|preact(?:\/hooks|\/compat)?)$/.test(module ?? "") && wanted.test(name);
  });
};

function contextsIn(syntax: Syntax): Context[] {
  return fromReact(syntax, /^createContext$/).map((call) => ({
    ...placeAt(syntax, call.start),
    name: declaredBefore(syntax, call.start)?.name,
    start: startOf(syntax, call.args[0]),
  }));
}

function startOf(syntax: Syntax, value: Range | undefined): Context["start"] {
  if (value === undefined) return "empty";
  const top = topIndexes(syntax, value);
  const claims = top.filter((index) => textAt(syntax, index) === "as");
  const last = claims.at(-1);
  if (last !== undefined && textAt(syntax, last + 1) !== "const")
    return canBeEmpty(syntax, [last + 1, value[1]]) ? "empty" : "claimed";
  const isEmpty = /^(?:null|undefined)$/.test(textAt(syntax, value[0]));
  if (!isEmpty) return isPlain(syntax, value) ? "plain" : "filled";
  return textAt(syntax, value[0] + 1) === "!" ? "claimed" : "empty";
}

const isPlain = (syntax: Syntax, [from, to]: Range): boolean =>
  to - from === 1 &&
  (/^(?:true|false)$/.test(textAt(syntax, from)) ||
    /^(?:string|number)$/.test(syntax.tokens[from]?.kind ?? ""));

const canBeEmpty = (syntax: Syntax, type: Range): boolean =>
  topIndexes(syntax, type).some((index) => /^(?:null|undefined)$/.test(textAt(syntax, index)));

function consumersIn(syntax: Syntax): Consumer[] {
  return fromReact(syntax, /^(?:use|useContext)$/).flatMap((call) => {
    const [from = 0, to = 0] = call.args[0] ?? [];
    // `use` reads a promise too, and that has no name like this.
    const context = textAt(syntax, to - 1);
    if (to - from === 0 || !/Context$|^[A-Z]/.test(context)) return [];
    return [{ ...placeAt(syntax, call.start), context, use: useOf(syntax, call) }];
  });
}

function useOf(syntax: Syntax, { start, end }: Call): Consumer["use"] {
  const next = textAt(syntax, end);
  if (next === "!") return "asserted";
  if (next === "as") {
    const close = endOfType(syntax, end + 1) ?? end + 1;
    return canBeEmpty(syntax, [end + 1, close]) ? "bare" : "claimed";
  }
  const block = indexesIn([end, blockAround(syntax, start)[1]]);
  const isGuarded = block.some((index) =>
    /^(?:throw|invariant|assert\w*)$/.test(textAt(syntax, index)),
  );
  return isGuarded ? "guarded" : "bare";
}

// ---- Components

/** craftsperson/typescript/type-component-props-explicitly */
export function checkProps(tree: Tree): Verdict {
  const paths = productionFiles(tree).filter((path) => path.endsWith(".tsx"));
  const code = readCode(tree, paths, /</);
  const components = functionsOf(code, (syntax, one) => {
    return (
      /^[A-Z]/.test(one.name) &&
      hasParamsOfComponent(syntax, one) &&
      indexesIn(one.body).some((at) => isElement(syntax, at))
    );
  });
  if (components.length + code.unread.length === 0)
    return notApplicable({ components: 0 }, "no TypeScript file has a component of React");
  const withProps = components.filter(({ one }) => one.params.length > 0);
  const at = (wanted: Contract): Place[] =>
    withProps.filter((each) => contractOf(each) === wanted).map(({ place }) => place);
  return judgeCode({
    signals: { components: components.length, with_props: withProps.length },
    faults: [{ places: at("none"), text: UNTYPED }],
    questions: [],
    code,
    clean: `${withProps.length} component(s) take props, and each says what they are`,
    limit:
      "A check cannot tell whether a prop is optional for a good reason, and it does not see a component that is made by a function of the project or a package.",
  });
}

const UNTYPED = "A component takes props and does not say what they are.";

/** The props, and then only a ref. A function that takes more makes something else. */
const hasParamsOfComponent = (syntax: Syntax, { params: [, second, third] }: NamedFunction) =>
  third === undefined && (second === undefined || /ref/i.test(textAt(syntax, second[0])));

const isElement = (syntax: Syntax, index: number): boolean =>
  syntax.tokens[index]?.kind === "jsx" && /^<(?!\/)/.test(textAt(syntax, index));

type Contract = "none" | "typed";

function contractOf({ syntax, one }: Found): Contract {
  if (one.hasTypeOfItsOwn) return "typed";
  const [from, to] = one.params[0] ?? [0, 0];
  const colon = after(syntax, from);
  if (textAt(syntax, colon) !== ":" || colon >= to) return "none";
  const isWeak = /^(?:any|unknown|object|Object|Function)$/.test(textAt(syntax, colon + 1));
  return isWeak && !/^[.<|&[]$/.test(textAt(syntax, colon + 2)) ? "none" : "typed";
}

// ---- Hooks

/** craftsperson/typescript/type-custom-hook-results-explicitly */
export function checkHooks(tree: Tree): Verdict {
  const paths = productionFiles(tree).filter((path) => /\.[cm]?tsx?$/.test(path));
  const code = readCode(tree, paths, /\buse[A-Z]/);
  const hooks = functionsOf(code, (syntax, one) => {
    return (
      /^use[A-Z0-9]/.test(one.name) &&
      callsHook(syntax, one) &&
      returnedValues(syntax, one).length > 0
    );
  });
  if (hooks.length + code.unread.length === 0)
    return notApplicable({ hooks: 0 }, "no hook of the project gives a result");
  const open = hooks.filter(({ one }) => one.returns === undefined && !one.hasTypeOfItsOwn);
  const exported = open.filter(({ one }) => one.isExported);
  const at = (isWanted: boolean): Place[] =>
    exported.filter((each) => onlyHandsOn(each) === isWanted).map(({ place }) => place);
  return judgeCode({
    signals: { hooks: hooks.length, without_a_result_type: open.length },
    faults: [{ places: at(false), text: INFERRED }],
    questions: [
      { places: at(true), text: HANDED_ON },
      {
        places: open.filter(({ one }) => !one.isExported).map(({ place }) => place),
        text: PRIVATE,
      },
    ],
    code,
    clean: `${hooks.length} hook(s) give a result, and each that others can use says what it is`,
    limit:
      "A check cannot tell whether the type names each state that a component has to deal with.",
  });
}

const INFERRED = "A hook that other files can use gives a result, and does not say what it is.";
const HANDED_ON =
  "A hook gives what another hook gives, and does not say what that is. Look whether that other hook says it.";
const PRIVATE =
  "A hook gives a result without a type, and only its own file uses it. Look whether a type helps there.";

/** A function with the name of a hook that uses one of React or of the project. */
const callsHook = (syntax: Syntax, { body }: NamedFunction): boolean =>
  indexesIn(body).some(
    (index) =>
      /^use(?:[A-Z]|$)/.test(textAt(syntax, index)) && /^[(<]$/.test(textAt(syntax, index + 1)),
  );

/** Whether all that a hook gives back is what one other hook does. */
const onlyHandsOn = ({ syntax, one }: Found): boolean =>
  returnedValues(syntax, one).every((start) =>
    callsOf(syntax).some(
      (call) =>
        call.start === start &&
        /^use(?:[A-Z]|$)/.test(call.names.at(-1) ?? "") &&
        /^(?:[;}]|)$|^(?:const|export|function|type|interface)$/.test(textAt(syntax, call.end)),
    ),
  );

type Found = { readonly syntax: Syntax; readonly one: NamedFunction; readonly place: Place };

const functionsOf = (
  { syntaxes }: Code,
  isWanted: (syntax: Syntax, one: NamedFunction) => boolean,
): Found[] =>
  syntaxes.flatMap((syntax) =>
    functionsAtTop(syntax)
      .filter((one) => isWanted(syntax, one))
      .map((one) => ({ syntax, one, place: placeAt(syntax, one.at) })),
  );
