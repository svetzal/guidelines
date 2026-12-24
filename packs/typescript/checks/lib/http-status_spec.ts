import { describe } from "node:test";
import { cases } from "./check-cases.ts";
import { checkHttpStatus } from "./http-status.ts";

describe("checkHttpStatus", () => {
  const path = "src/rates.ts";

  cases(checkHttpStatus, path, "fault", [
    "const response = await fetch(url); return response.json();",
    "const response = await fetch(url); const data = await response.json(); use(data.rates);",
    "const data = await (await fetch(url)).json();",
    "fetch(url).then((response) => response.json()).then(use);",
    "fetch(url).then(async (r) => { use(await r.json()); });",
    "const response = await globalThis.fetch(url, { method: 'POST' }); return response.json();",
    "const response = await this.deps.fetch(url); return await response.json();",
    "let response; try { response = await fetch(url); } catch { return; } use(await response.json());",
  ]);

  cases(checkHttpStatus, path, "question", [
    "const response = await fetch(url); return response.text();",
    "const r = await fetch(url); const data = await r.json(); if (!r.ok) throw new ApiError(data);",
    "const r = await fetch(url); const data = await r.json(); if (data.error) throw new Error();",
    "const r = await fetch(url); const { error, rates } = await r.json();",
  ]);

  cases(checkHttpStatus, path, "nothing", [
    "const response = await fetch(url); if (!response.ok) throw new ApiError(response.status); return response.json();",
    "const r = await fetch(url); if (r.status !== 200) return; return r.json();",
    "const response = await fetch(url); assertOk(response); return response.json();",
    "const response = await fetch(url); const { ok } = response; return response.json();",
    "fetch(url).then((r) => { if (!r.ok) throw new Error(); return r.json(); });",
    "fetch(url).then(check).then((r) => r.json());",
    "return fetch(url);",
    "let r; try { r = await fetch(url); } catch { return; } if (!r.ok) return; use(await r.json());",
  ]);

  cases(checkHttpStatus, path, "not applicable", [
    "import { fetch } from './client.ts'; const r = await fetch(url); return r.json();",
    "async function fetch(url) { return find(url); } const r = await fetch(url); return r.json();",
    "const r = await fetch('data:,{}'); return r.json();",
    "// fetch(url)",
    "class Client { async fetch(url) { return find(url); } }",
  ]);
});
