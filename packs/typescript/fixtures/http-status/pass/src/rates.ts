export async function ratesFrom(url: string): Promise<unknown> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`the rates answer ${response.status}`);
  return response.json();
}

export const namesFrom = (url: string): Promise<unknown> =>
  fetch(url).then((response) => {
    if (response.status !== 200) throw new Error("no names");
    return response.json();
  });

/** The service says in the body what went wrong, so only a reader can judge this. */
export async function tokenFrom(url: string): Promise<string> {
  const response = await fetch(url, { method: "POST" });
  const answer = Answer.parse(await response.json());
  if (!response.ok) throw new Error(answer.reason);
  return answer.token;
}
