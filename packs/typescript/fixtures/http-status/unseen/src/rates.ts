export async function ratesFrom(url: string): Promise<unknown> {
  // It does not look at response.ok.
  const response = await fetch(url);
  return response.json();
}

export const namesFrom = (url: string): Promise<unknown> =>
  fetch(url).then((response) => response.json());
