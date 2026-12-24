import { createContext, type ReactNode, useContext, useEffect, useState } from "react";

export type Session = { user: string };

const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (session === null) throw new Error("useSession needs a SessionProvider");
  return session;
}

/** It gives no result, so there is nothing to declare. */
export function useTitle(title: string) {
  useEffect(() => {
    document.title = title;
    return () => {
      document.title = "";
    };
  }, [title]);
}

type SessionProviderProps = { children: ReactNode };

export function SessionProvider({ children }: SessionProviderProps) {
  const [session] = useState<Session>({ user: "Sam" });
  return <SessionContext.Provider value={session}>{children}</SessionContext.Provider>;
}
