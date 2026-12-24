/**
 * Splits TypeScript or JavaScript into tokens, JSX included. It is no parser. Where the
 * characters can be read in two ways, or do not add up, it says so, because a check must
 * not find a fault in text that it may have misread.
 */

export type Token = {
  readonly kind: "word" | "number" | "string" | "template" | "regex" | "punct" | "jsx";
  readonly text: string;
  readonly at: number;
  readonly end: number;
  /**
   * The index of the other end of a bracket, of a template with `${..}` or of a JSX
   * element, and -1 for all other tokens.
   */
  partner: number;
};

/** A comment, with its marks. */
export type Span = { readonly text: string; readonly at: number };
/** A place from where on the tokens can be wrong, and why. */
export type Doubt = { readonly at: number; readonly why: string };

export type Tokens = {
  readonly tokens: readonly Token[];
  readonly comments: readonly Span[];
  readonly doubts: readonly Doubt[];
};

/** Whether a file can hold JSX. In `.ts`, `<Name>` is a type. */
export const canHoldJsx = (path: string): boolean => /\.(?:tsx|jsx|[cm]?js)$/.test(path);

const BLANK = /(?:\s|\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$))+/y;
const COMMENT = /\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)/g;
const WORD = /#?[\p{ID_Start}$_\\][\p{ID_Continue}$\p{Join_Control}\\]*/uy;
const NUMBER = /(?:0[xob][\da-f_]+|\d[\d_]*(?:\.[\d_]*)?(?:e[+-]?\d+)?)n?/iy;
const STRING = /"(?:[^"\\\n]|\\[\s\S])*"?|'(?:[^'\\\n]|\\[\s\S])*'?/y;
const REGEX = /\/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n[])+\/[a-z]*/y;
const PUNCT = /=>|\?\.(?!\d)|\.\.\.|\+\+|--|[!=]==?|&&=?|\|\|=?|\?\?=?|[\s\S]/y;
/** The text of a template up to its end, or up to the next `${`. */
const TEMPLATE = /(?:[^`\\$]|\\[\s\S]|\$(?!\{))*(?:`|\$\{)?/y;
const JSX_START = /<(?:([\p{ID_Start}_$][\p{ID_Continue}$.:-]*)|(?=\s*>))/uy;
/** In TSX, `<T,>`, `<T = U>` and `<T extends U>` start a function and no element. */
const TYPE_PARAMETER = /<(?:const\s+)?[\w$]+\s*(?:[,=]|extends\s)/y;
const JSX_NAME = /[\p{ID_Start}_$][\p{ID_Continue}$:.-]*/uy;
const JSX_STRING = /"[^"]*"|'[^']*'/y;
const JSX_TEXT = /[^<{]+/y;
const JSX_END = /<\/\s*([^\s>]*)\s*>/y;

/** After one of these words comes a value, and after another word an operator. */
const BEFORE_VALUE =
  /^(?:await|case|default|delete|do|else|extends|in|instanceof|new|of|return|throw|typeof|void|yield)$/;
/** These can be names too, so what comes after them is not certain. */
const CAN_BE_A_NAME = /^(?:await|of|yield)$/;
const CONTROL = /^(?:if|while|for|with)$/;
const CLOSERS: Readonly<Record<string, string>> = { "(": ")", "[": "]", "{": "}" };
const DEEPEST = 1000;

type Position = "value" | "operator" | "unsure";

export function tokenize(source: string, holdsJsx = false): Tokens {
  const scanner = new Scanner(source, holdsJsx);
  scanner.code(undefined);
  return scanner;
}

class Scanner implements Tokens {
  readonly tokens: Token[] = [];
  readonly comments: Span[] = [];
  readonly doubts: Doubt[] = [];
  readonly #source: string;
  readonly #holdsJsx: boolean;
  #at = 0;
  #depth = 0;
  /** The braces that end a block, so that a value can follow, and those of an object. */
  readonly #blocks = new Map<number, Position>();

  constructor(source: string, holdsJsx: boolean) {
    this.#source = source;
    this.#holdsJsx = holdsJsx;
    // The first line of a program can say what runs it.
    if (source.startsWith("#!")) this.#at = source.split("\n", 1)[0]?.length ?? 0;
  }

  /** Reads up to the bracket that closes what was opened, or to the end of the file. */
  code(closer: string | undefined): void {
    this.#depth++;
    if (this.#depth > DEEPEST) {
      this.#doubt("the brackets are nested too deep");
      this.#at = this.#source.length;
    }
    for (;;) {
      this.#blank();
      if (this.#at >= this.#source.length) {
        if (closer !== undefined) this.#doubt(`a bracket is not closed with ${closer}`);
        break;
      }
      if (this.#source.charAt(this.#at) === closer) break;
      this.#token();
    }
    this.#depth--;
  }

  #token(): void {
    const char = this.#source.charAt(this.#at);
    if (char === "`") this.#template();
    else if (char === '"' || char === "'") this.#string();
    else if (/\d/.test(char)) this.#add("number", this.#match(NUMBER));
    else if (char === "/" && this.#startsRegex()) this.#add("regex", this.#match(REGEX));
    else if (char === "<" && this.#startsElement()) this.#element();
    else {
      const word = this.#match(WORD);
      if (word !== "") this.#add("word", word);
      else this.#punct();
    }
  }

  #punct(): void {
    const text = this.#match(PUNCT);
    const closer = CLOSERS[text];
    if (closer === undefined) {
      if (/^[)\]}]$/.test(text)) this.#doubt(`${text} closes nothing`);
      this.#add("punct", text);
      return;
    }
    const after = text === "{" ? this.#afterBrace() : "operator";
    const open = this.#add("punct", text);
    this.code(closer);
    if (this.#at >= this.#source.length) return;
    this.#pair(open, this.#add("punct", this.#match(PUNCT)));
    if (text === "{") this.#blocks.set(this.tokens.length - 1, after);
  }

  #string(): void {
    const text = this.#match(STRING);
    if (text.length < 2 || !text.endsWith(text.charAt(0))) this.#doubt("a string is not closed");
    this.#add("string", text);
  }

  #template(): void {
    let part = `\`${this.#match(TEMPLATE, 1)}`;
    const open = this.#add("template", part);
    while (part.endsWith("${")) {
      this.code("}");
      if (this.#at >= this.#source.length) return;
      part = `}${this.#match(TEMPLATE, 1)}`;
      const next = this.#add("template", part);
      if (!part.endsWith("${")) this.#pair(open, next);
    }
    if (part.length < 2 || !part.endsWith("`")) this.#doubt("a template is not closed");
  }

  /** `<Name ..>`, `</Name>` and all in between, or `<Name .. />`. */
  #element(): void {
    this.#depth++;
    if (this.#depth > DEEPEST) this.#at = this.#source.length;
    const text = this.#match(JSX_START);
    const open = this.#add("jsx", text);
    if (this.#attributes() === "children") this.#children(text.slice(1));
    this.#pair(open, this.tokens.length - 1);
    this.#depth--;
  }

  /** Reads up to the end of the tag, and says whether children follow. */
  #attributes(): "children" | "nothing" {
    for (;;) {
      this.#blank();
      const char = this.#source.charAt(this.#at);
      if (this.#source.startsWith("/>", this.#at)) {
        this.#add("jsx", this.#take(2));
        return "nothing";
      }
      if (char === ">") {
        this.#add("jsx", this.#take(1));
        return "children";
      }
      if (!this.#attribute(char)) {
        this.#doubt("this is no JSX that a check can read");
        return "nothing";
      }
    }
  }

  #attribute(char: string): boolean {
    if (char === "{") this.#punct();
    else if (char === "=") this.#add("jsx", this.#take(1));
    else if (char === "<" && this.tokens.at(-1)?.text === "=") this.#element();
    else if (char === "<") return this.#typeArguments();
    else {
      const [text, kind] = [this.#match(JSX_NAME), "jsx" as const];
      const value = text === "" ? this.#match(JSX_STRING) : "";
      if (text === "" && value === "") return false;
      this.#add(text === "" ? "string" : kind, text || value);
    }
    return true;
  }

  /** `<Select<Option> ..>` */
  #typeArguments(): boolean {
    let depth = 0;
    do {
      this.#blank();
      if (this.#at >= this.#source.length) return false;
      const char = this.#source.charAt(this.#at);
      if (char === "<") depth++;
      if (char === ">") depth--;
      if (char === "<" || char === ">") this.#add("punct", this.#take(1));
      else this.#token();
    } while (depth > 0);
    return true;
  }

  #children(name: string): void {
    for (;;) {
      this.#match(JSX_TEXT);
      if (this.#at >= this.#source.length) {
        this.#doubt(`<${name}> is not closed`);
        return;
      }
      if (this.#source.charAt(this.#at) === "{") this.#punct();
      else if (this.#source.startsWith("</", this.#at)) {
        const end = this.#match(JSX_END);
        if (end.replace(/^<\/\s*|\s*>$/g, "") !== name) this.#doubt(`<${name}> is not closed`);
        this.#add("jsx", end === "" ? this.#take(2) : end);
        return;
      } else if (this.#match(JSX_START, 0, "look") === "") {
        this.#doubt("this is no JSX that a check can read");
        return;
      } else this.#element();
    }
  }

  #startsElement(): boolean {
    if (!this.#holdsJsx || this.#position(this.tokens.length - 1) === "operator") return false;
    if (this.#match(TYPE_PARAMETER, 0, "look") !== "") return false;
    const name = this.#match(JSX_START, 0, "look");
    if (name === "") return false;
    // `<T>(value: T) => ..` looks like an element, and nothing closes it.
    const isBare = /^\s*>/.test(this.#source.slice(this.#at + name.length, this.#at + 200));
    return !isBare || this.#source.includes(`</${name.slice(1)}`, this.#at);
  }

  #startsRegex(): boolean {
    const position = this.#position(this.tokens.length - 1);
    if (position === "operator") return false;
    const isRegex = this.#match(REGEX, 0, "look") !== "";
    if (position === "unsure" ? isRegex : !isRegex)
      this.#doubt("a / can divide or start a regular expression");
    return isRegex && position === "value";
  }

  /** What can come after a token: a value, which can start with `/` or `<`, or an operator. */
  #position(index: number): Position {
    const token = this.tokens[index];
    if (token === undefined) return "value";
    const before = this.tokens[index - 1];
    if (token.kind === "template") return token.text.endsWith("${") ? "value" : "operator";
    if (token.kind === "word") {
      const isKeyword = BEFORE_VALUE.test(token.text) && !/^\??\.$/.test(before?.text ?? "");
      if (!isKeyword) return "operator";
      return CAN_BE_A_NAME.test(token.text) ? "unsure" : "value";
    }
    if (token.kind !== "punct") return "operator";
    if (token.text === ")") {
      const word = this.tokens[token.partner - 1];
      return CONTROL.test(word?.text ?? "") ? "value" : "operator";
    }
    if (token.text === "}") return this.#blocks.get(index) ?? "unsure";
    // `x++ / 2` divides, and nothing can be added to a regular expression.
    if (/^(?:\]|\+\+|--)$/.test(token.text)) return "operator";
    // `x! / 2` divides, and `!/x/` does not.
    if (token.text === "!") return this.#isAfterValue(index) ? "operator" : "value";
    return "value";
  }

  #isAfterValue(index: number): boolean {
    const [before, token] = [this.tokens[index - 1], this.tokens[index]];
    return before?.end === token?.at && this.#position(index - 1) === "operator";
  }

  /** What can come after the brace that closes the one that starts here. */
  #afterBrace(): Position {
    const last = this.tokens.at(-1);
    if (last?.text === ":") return "unsure";
    if (last === undefined || /^(?:=>|[;{}]|else|do|try|finally)$/.test(last.text)) return "value";
    return this.#position(this.tokens.length - 1) === "value" && last.text !== ")"
      ? "operator"
      : "value";
  }

  #blank(): void {
    const at = this.#at;
    const text = this.#match(BLANK);
    if (!text.includes("/")) return;
    for (const { 0: comment, index } of text.matchAll(COMMENT)) {
      this.comments.push({ text: comment, at: at + index });
      if (comment.startsWith("/*") && !/^\/\*[\s\S]*\*\/$/.test(comment))
        this.#doubt("a comment is not closed");
    }
  }

  #add(kind: Token["kind"], text: string): number {
    this.tokens.push({ kind, text, at: this.#at - text.length, end: this.#at, partner: -1 });
    return this.tokens.length - 1;
  }

  #pair(open: number, close: number): void {
    const [one, other] = [this.tokens[open], this.tokens[close]];
    if (one === undefined || other === undefined) return;
    one.partner = close;
    other.partner = open;
  }

  #doubt(why: string): void {
    this.doubts.push({ at: this.#at, why });
  }

  #take(length: number): string {
    this.#at += length;
    return this.#source.slice(this.#at - length, this.#at);
  }

  /** What the pattern matches here, or `skip` characters further, and goes behind it. */
  #match(pattern: RegExp, skip = 0, mode: "take" | "look" = "take"): string {
    pattern.lastIndex = this.#at + skip;
    const text = pattern.exec(this.#source)?.[0] ?? "";
    if (mode === "take") this.#at += skip + text.length;
    return text;
  }
}
