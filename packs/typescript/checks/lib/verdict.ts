/** The answers that a check can give, as checks/README.md describes them. */

export type Location = { readonly path: string; readonly line?: number };

/** A place, and what else the signals say of it. */
export type Place = { readonly where: string; readonly line?: number | undefined };

export type Verdict = {
  readonly applicable: boolean;
  readonly followed: boolean | null;
  readonly signals: Readonly<Record<string, unknown>>;
  readonly evidence: readonly string[];
  readonly locations: readonly Location[];
  readonly to_judge?: readonly { readonly text: string; readonly locations: readonly Location[] }[];
};

/** Places that are no faults, and that only a person can settle. */
export type Question = { readonly places: readonly Place[]; readonly text: string };

type Signals = Verdict["signals"];

/** Each place once, and with its line when that is known. */
function locations(places: readonly Place[]): Location[] {
  const all = places.map(({ where: path, line }) =>
    line === undefined ? { path } : { path, line },
  );
  return [...new Map(all.map((one) => [JSON.stringify(one), one])).values()];
}

export function refuted(
  signals: Signals,
  evidence: readonly string[],
  places: readonly Place[],
): Verdict {
  return { applicable: true, followed: false, signals, evidence, locations: locations(places) };
}

export function notApplicable(signals: Signals, reason: string): Verdict {
  return { applicable: false, followed: false, signals, evidence: [reason], locations: [] };
}

/** No fault was found, which does not show that there is none. */
export function unproven(
  signals: Signals,
  evidence: readonly string[],
  questions: readonly Question[] = [],
): Verdict {
  const asked = questions.filter((question) => question.places.length > 0);
  const verdict = { applicable: true, followed: null, signals, evidence, locations: [] };
  if (asked.length === 0) return verdict;
  const to_judge = asked.map(({ places, text }) => ({ text, locations: locations(places) }));
  return { ...verdict, to_judge };
}

/** `1 spec` or `2 specs`. */
export const count = (number: number, thing: string): string =>
  `${number} ${thing}${number === 1 ? "" : "s"}`;

/** `src/a.ts, src/b.ts and 4 more` */
export function listed(names: readonly string[]): string {
  const shown = names.slice(0, 5).join(", ");
  return names.length > 5 ? `${shown} and ${names.length - 5} more` : shown;
}
