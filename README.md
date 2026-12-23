# Agentic Engineering Guidelines

Guardrails for AI-assisted software development — a collection of agents,
skills, and quality guidance that keep agentic coding tools productive and
consistent.

## What's Here

- **[`plugins/`](plugins/)** — The plugins published by the `svetzal-guidelines`
  marketplace ([`.claude-plugin/marketplace.json`](.claude-plugin/marketplace.json)).
  Each plugin holds its own `agents/` and/or `skills/`:
  - **Ecosystem plugins** — opinionated "craftsperson" agents for each
    language/framework stack (`python-ecosystem`, `rust-ecosystem`,
    `jvm-ecosystem`, …). Each agent enforces quality gates, vertical slices,
    and language-idiomatic patterns.
  - **Functional plugins** — task skills such as `design`, `technical-writing`,
    `image-generators`, `local-media`, and `product-atlas`.
  - **Personal plugins** — `stacey-voice`.
- **[`intents/`](intents/README.md)** and **`ecosystems.toml`** — The intent
  atlas: falsifiable engineering intent records and the ecosystem sensors that
  detect a project's stack.
- **`packs/`** — Language packs. Each has the intents of its language. Those for
  [Rust](packs/rust/README.md), [Elixir](packs/elixir/README.md),
  [Python](packs/python/README.md) and [TypeScript](packs/typescript/README.md) also have
  the validators that check them, and the fixtures for those.
- **[`checks/`](checks/README.md)** — Codified validators for intent records: the
  protocol for the executables behind `static-check` evidence entries, and the
  calibration gate that proves each one can pass and fail.
- **[`site/`](site/README.md)** — Generator for the intent atlas site published
  to GitHub Pages.
- **[`facets/`](facets/README.md)** — Authoring-time building blocks composed
  into craftsperson agents.
- **[`docs/`](docs/)** — Authoring guides for
  [agents](docs/authoring-agents.md) and [skills](docs/authoring-skills.md),
  [making your own agent](docs/making-your-own-agent.md), and application-level
  [conventions](docs/conventions/README.md).
- **`AGENTS.md`** — Baseline standards (versioning, frontmatter, file
  conventions) shared by all agents and skills in this repo.

## UI and UX guidance

The [Product Atlas plugin](plugins/product-atlas/README.md) generates documentation
for stakeholders from existing code or documentation. It compares implementation
with intent, curates intent by topic, and keeps unresolved questions separate.
Run `/product-atlas:generate-documentation` to configure sources and generate
the documentation.

The [design plugin](plugins/design/) contains visual design theory and CLI UX.

## Why This Exists

AI coding agents are powerful but unconstrained — they'll happily skip tests,
ignore linters, invent abstractions nobody asked for, and commit without running
quality checks. These guidelines give agents a clear set of engineering
principles to follow:

- **Quality gates** — tests, linting, formatting, and security scans must pass
  before work is done
- **Simple Design Heuristics** — tests pass, reveals intent, no knowledge
  duplication, minimal entities
- **Functional core / imperative shell** — pure logic at the center, I/O at the
  boundaries
- **Vertical slices** — one user outcome at a time, through every layer
- **Stable contracts** — care over changes that other systems rely on
- **Documentation sync** — docs stay aligned with code

## Getting Started

Add the marketplace in Claude Code, then install the plugins you need:

```text
/plugin marketplace add svetzal/guidelines
/plugin install python-ecosystem@svetzal-guidelines
```

For other coding agents, install individual agents and skills with
[cmx](https://github.com/svetzal/context-mixer2) from the `guidelines` source.

For details on creating your own agents, see
[docs/making-your-own-agent.md](docs/making-your-own-agent.md).

## Author

Stacey Vetzal — <stacey@vetzal.com>
