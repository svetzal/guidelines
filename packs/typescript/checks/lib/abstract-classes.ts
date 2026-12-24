import { type Finding, judgeCode, placeAt, productionFiles, readCode } from "./code-verdict.ts";
import { packagesOf } from "./packages.ts";
import {
  endOfAngles,
  indexesIn,
  inside,
  isName,
  isWord,
  type Range,
  type Syntax,
  textAt,
  topIndexes,
} from "./syntax.ts";
import type { Tree } from "./tree.ts";
import { notApplicable, type Place, type Verdict } from "./verdict.ts";

/** Whether a contract is an interface, and code is not shared through a base class. */

type Class = Place & {
  readonly name: string;
  readonly isAbstract: boolean;
  /** The class behind `extends`, or undefined. */
  readonly base: string | undefined;
  readonly abstractMembers: number;
  /** Members with a value or a body. */
  readonly otherMembers: number;
};

/** craftsperson/typescript/use-interfaces-for-contracts */
export function checkContracts(tree: Tree): Verdict {
  return judgeClasses(tree, (classes, isToken) => {
    const pure = classes.filter((one) => isContract(one) && !isToken);
    const tokens = classes.filter((one) => isContract(one) && isToken);
    const mixed = classes.filter((one) => one.isAbstract && !isContract(one));
    return {
      faults: [{ places: pure, text: PURE }],
      questions: [
        { places: tokens, text: TOKEN },
        { places: mixed, text: MIXED },
      ],
    };
  });
}

/** craftsperson/typescript/bun-cli/compose-through-interfaces */
export function checkComposition(tree: Tree): Verdict {
  return judgeClasses(tree, (classes) => {
    const errors = errorsAmong(classes);
    const abstract = classes.filter(({ isAbstract }) => isAbstract);
    const own = new Set(classes.map(({ name }) => name));
    const inherits = classes.filter(
      (one) =>
        !one.isAbstract && one.base !== undefined && own.has(one.base) && !errors.has(one.name),
    );
    const onAbstract = new Set(abstract.map(({ name }) => name));
    return {
      faults: [{ places: abstract.filter(({ name }) => !errors.has(name)), text: ABSTRACT }],
      questions: [
        { places: abstract.filter(({ name }) => errors.has(name)), text: ERROR },
        { places: inherits.filter(({ base = "" }) => !onAbstract.has(base)), text: INHERITS },
      ],
    };
  });
}

const PURE = "An abstract class has only a contract and no code, so it can be an interface.";
const TOKEN =
  "An abstract class has only a contract. The framework of this project can need a class to find it by. Look whether it does.";
const MIXED =
  "An abstract class has a contract and code together. Look whether the contract can be an interface, and the code something that others hold.";
const ABSTRACT = "Code shares behavior or a contract through an abstract class.";
const ERROR =
  "A family of errors has an abstract class at its top. Look whether that is there for more than the name.";
const INHERITS =
  "A class takes its behavior from another class of the project. Look whether it can hold that one.";

function judgeClasses(
  tree: Tree,
  find: (
    classes: readonly Class[],
    isToken: boolean,
  ) => { faults: Finding[]; questions: Finding[] },
): Verdict {
  const code = readCode(tree, productionFiles(tree), /\bclass\b/);
  const classes = code.syntaxes.flatMap(classesIn);
  if (classes.length + code.unread.length === 0)
    return notApplicable({ classes: 0 }, "there is no class");
  const isToken = packagesOf(tree).all.some(({ dependencies }) =>
    ["@angular/core", "@nestjs/common"].some((name) => dependencies.has(name)),
  );
  return judgeCode({
    signals: {
      classes: classes.length,
      abstract_classes: classes
        .filter(({ isAbstract }) => isAbstract)
        .map(({ where, line, name }) => ({ where, line, name })),
    },
    ...find(classes, isToken),
    code,
    clean: `${classes.length} class(es), and none is an abstract class that this intent rules out`,
    limit:
      "A check cannot tell whether what others can replace has a contract of its own, or whether a class is the best way to share something.",
  });
}

const isContract = ({ isAbstract, abstractMembers, otherMembers, base }: Class): boolean =>
  isAbstract && abstractMembers > 0 && otherMembers === 0 && base === undefined;

/** The classes that come from an `Error`, whatever is between. */
function errorsAmong(classes: readonly Class[]): ReadonlySet<string> {
  const errors = new Set<string>();
  const isError = ({ base }: Class): boolean =>
    base !== undefined && (/(?:Error|Exception)$/.test(base) || errors.has(base));
  for (let size = -1; size !== errors.size; ) {
    size = errors.size;
    for (const one of classes) if (isError(one)) errors.add(one.name);
  }
  return errors;
}

function classesIn(syntax: Syntax): Class[] {
  return syntax.tokens.flatMap((token, index) => {
    if (token.text !== "class" || !isName(syntax, index) || !isWord(syntax, index + 1)) return [];
    let at = index + 1;
    const name = textAt(syntax, at) === "extends" ? "" : textAt(syntax, at++);
    if (textAt(syntax, at) === "<") at = endOfAngles(syntax, at) ?? at;
    const base = textAt(syntax, at) === "extends" ? baseAt(syntax, at + 1) : undefined;
    const open = indexesIn([at, syntax.tokens.length]).find(
      (one) => textAt(syntax, one) === "{" && syntax.outer[one] === syntax.outer[index],
    );
    if (open === undefined) return [];
    const isAbstract = textAt(syntax, index - 1) === "abstract";
    return [
      {
        ...placeAt(syntax, index),
        name,
        isAbstract,
        base,
        ...members(syntax, inside(syntax, open)),
      },
    ];
  });
}

/** `Base` for `extends Base<T>` and `extends library.Base`. */
function baseAt(syntax: Syntax, index: number): string {
  let at = index;
  while (textAt(syntax, at + 1) === ".") at += 2;
  return textAt(syntax, at);
}

/** Counts what a class declares: the bodies and the values, and what is only abstract. */
function members(syntax: Syntax, body: Range): Pick<Class, "abstractMembers" | "otherMembers"> {
  const top = topIndexes(syntax, body);
  const abstractMembers = top.filter((index) => textAt(syntax, index) === "abstract").length;
  const otherMembers = top.filter((index) => {
    const text = textAt(syntax, index);
    // The braces of a type, as in `abstract find(): { name: string }`, hold no code.
    return text === "=" || (text === "{" && startsBody(syntax, index));
  }).length;
  return { abstractMembers, otherMembers };
}

function startsBody(syntax: Syntax, brace: number): boolean {
  const before = textAt(syntax, brace - 1);
  if (/^(?:[:|&]|=>)$/.test(before)) return false;
  return !/^(?:keyof|readonly)$/.test(before);
}
