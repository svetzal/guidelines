import { createContext, useContext, useState } from "react";

export type Session = { user: string };

const SessionContext = createContext<Session>({} as Session);
const NameContext = createContext<string | null>(null);

export const useName = (): string => useContext(NameContext)!;

export function useCount() {
  const [count, setCount] = useState(0);
  return { count, add: () => setCount(count + 1) };
}

export const SessionProvider = ({ children, session }) => (
  <SessionContext.Provider value={session}>{children}</SessionContext.Provider>
);

export function Greeting(props: any) {
  return <p>Don't greet {props.name}</p>;
}
