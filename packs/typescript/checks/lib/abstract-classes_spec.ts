import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { checkComposition, checkContracts } from "./abstract-classes.ts";
import { cases, outcomeOf } from "./check-cases.ts";

const path = "src/store.ts";
const PURE =
  "export abstract class Store<T> { abstract find(id: string): { name: T }; abstract readonly size: number; }";

describe("checkContracts", () => {
  cases(checkContracts, path, "fault", [PURE]);

  cases(checkContracts, path, "question", [
    "abstract class Store { abstract find(): string; first() { return this.find(); } }",
    "abstract class Store { abstract find(): string; size = 0; }",
    "abstract class Store { log() {} }",
    "abstract class Store extends Base { abstract find(): string; }",
  ]);

  cases(checkContracts, path, "nothing", [
    "interface Store { find(): string } class Memory implements Store { find() { return ''; } }",
    "class Memory extends Store {}",
    "// abstract class Store {}\nclass Memory { text = 'abstract class A { abstract b(): void }'; }",
  ]);

  cases(checkContracts, path, "not applicable", [
    "interface Store { find(): string }",
    "a.class = 1;",
  ]);

  it("asks when a framework finds things by their class", () =>
    assert.equal(
      outcomeOf(checkContracts, {
        [path]: PURE,
        "package.json": `{ "dependencies": { "@nestjs/common": "1" } }`,
      }),
      "question",
    ));
});

describe("checkComposition", () => {
  cases(checkComposition, path, "fault", [
    PURE,
    "abstract class Store { log() {} } class Memory extends Store {}",
  ]);

  cases(checkComposition, path, "question", [
    "class Store {} class Memory extends Store {}",
    "abstract class AppError extends Error {} class NotFound extends AppError {}",
  ]);

  cases(checkComposition, path, "nothing", [
    "class NotFound extends Error {} class NoUser extends NotFound {}",
    "import { EventEmitter } from 'node:events'; class Bus extends EventEmitter {}",
  ]);
});
