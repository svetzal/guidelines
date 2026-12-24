export async function ratesFrom(url: string): Promise<number[]> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`the rates answer ${response.status}`);
  return (await response.json()) as number[];
}
