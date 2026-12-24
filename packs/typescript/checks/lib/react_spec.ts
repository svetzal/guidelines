import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { cases, outcomeOf } from "./check-cases.ts";
import { checkContexts, checkHooks, checkProps } from "./react.ts";

const path = "src/session.tsx";

describe("checkContexts", () => {
  const FROM = "import { createContext, useContext } from 'react';";

  cases(checkContexts, path, "fault", [
    `${FROM} const Session = createContext<Session>({} as Session);`,
    `${FROM} const Session = createContext<Session>(null as any);`,
    `${FROM} const Session = createContext<Session>(null!);`,
    `${FROM} const Session = createContext(undefined as unknown as Session);`,
    `import * as React from 'react'; const Session = React.createContext<Session>({} as Session);`,
    `${FROM} export const useSession = () => useContext(Session)!;`,
    `${FROM} const Session = createContext<A | null>(null); const useSession = () => useContext(Session) as A;`,
  ]);

  cases(checkContexts, path, "question", [
    `${FROM} const Session = createContext<Session>({ user: '', leave: () => {} });`,
    `${FROM} const Session = createContext<A | null>(null); const useSession = () => useContext(Session);`,
  ]);

  cases(checkContexts, path, "nothing", [
    `${FROM} const Session = createContext<A | null>(null); function useSession(): A { const a = useContext(Session); if (!a) throw new Error('no provider'); return a; }`,
    `${FROM} const Session = createContext(null as A | null);`,
    `${FROM} const Session = createContext<A | undefined>(undefined);`,
    `${FROM} const Dark = createContext(false);`,
    `${FROM} const row = useContext(Row) as RowOf<A>;`,
  ]);

  cases(checkContexts, path, "not applicable", [
    "const context = createContext({} as Session);",
    "import { createContext } from 'node:vm'; createContext({} as Session);",
  ]);
});

describe("checkProps", () => {
  cases(checkProps, path, "fault", [
    "export function Card({ name }) { return <p>{name}</p>; }",
    "export const Card = ({ name }) => <p>{name}</p>;",
    "export const Card = (props: any) => <p>{props.name}</p>;",
    "export const Card = ({ name }: any) => <p>{name}</p>;",
    "const Card = memo((props) => <p>{props.name}</p>);",
  ]);

  cases(checkProps, path, "nothing", [
    "export function Card({ name }: CardProps) { return <p>{name}</p>; }",
    "export const Card = ({ name }: { name: string }) => <p>{name}</p>;",
    "export const Card: FC<CardProps> = ({ name }) => <p>{name}</p>;",
    "export const Card = memo(forwardRef<A, CardProps>((props, ref) => <p ref={ref} />));",
    "export const Card = () => <p />;",
    "export function Card({ size = 1 }: CardProps = {}) { return <p />; }",
  ]);

  cases(checkProps, path, "not applicable", [
    "export const card = ({ name }) => <p>{name}</p>;",
    "export const Price = ({ sum }) => sum * 2;",
    "export const Decorate = (Story, context) => <Story />;",
  ]);

  it("does not apply to files that can have no types", () =>
    assert.equal(
      outcomeOf(checkProps, { "src/a.jsx": "export const Card = ({ a }) => <p>{a}</p>;" }),
      "not applicable",
    ));

  it("finds no fault in a file that it cannot read", () =>
    assert.equal(
      outcomeOf(checkProps, { [path]: "export const Card = ({ a }) => <p>{a}</b>;" }),
      "question",
    ));
});

describe("checkHooks", () => {
  cases(checkHooks, path, "fault", [
    "export function useSize() { const [size] = useState(0); return size; }",
    "export const useSize = () => { const [size] = useState(0); return { size }; };",
    "const useSize = () => { return [useState(0)]; }; export { useSize };",
    "export default function useSize() { const a = useRef(0); if (b) return a; return null; }",
  ]);

  cases(checkHooks, path, "question", [
    "function useSize() { const [size] = useState(0); return size; }",
    "export const useRates = (day: string) => useFetch<Rates>(`/rates/${day}`);",
    "export function useRates() { return useFetch<Rates>('/rates'); }",
  ]);

  cases(checkHooks, path, "nothing", [
    "export function useSize(): number { const [size] = useState(0); return size; }",
    "export const useSize = (): Size => { const [size] = useState(0); return { size }; };",
    "export const useSize: () => number = () => { const [size] = useState(0); return size; };",
    "export function useSize(a: string): number; export function useSize(a: any) { useState(0); return 1; }",
  ]);

  cases(checkHooks, path, "not applicable", [
    "export function useTitle(text: string) { useEffect(() => { set(text); return () => reset(); }); }",
    "export function useful() { return useState(0); }",
    "export function useColor(text: string) { return text.trim(); }",
  ]);
});
