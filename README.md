# Agentic Engineering Guidelines

Guardrails for AI-assisted software development — a collection of agents,
skills, and quality guidance that keep agentic coding tools productive and
consistent.

## What's Here

- **`agents/`** — Opinionated "craftsperson" agents for 16 language/framework
  stacks. Each agent enforces quality gates, vertical slices, and
  language-idiomatic patterns. See [agents/README.md](agents/README.md).
- **`skills/`** — Reusable skills following the [Agent Skills
  specification](https://agentskills.io/specification). See
  [skills/README.md](skills/README.md).
- **`conventions/`** — Application-level design conventions (CLI UX, and more to
  come) gathered as plain documentation before graduating into skills. See
  [conventions/README.md](conventions/README.md).
- **`checks/`** — Codified validators for intent records: the executables behind
  `static-check` evidence entries, which a verifier runs against a project's
  source to decide whether it holds the intent, plus the calibration fixtures
  that prove each one can pass and fail. See
  [checks/README.md](checks/README.md).
- **`AGENTS.md`** — Baseline standards (versioning, frontmatter, file
  conventions) shared by all agents and skills in this repo.

## UI and UX guidance

The [Product Atlas plugin](plugins/product-atlas/README.md) generates documentation
for stakeholders from existing code or documentation. It compares implementation
with intent, curates intent by topic, and keeps unresolved questions separate.
Run `/product-atlas:generate-documentation` to configure sources and generate
the documentation.

The [design plugin](plugins/design/) contains visual design theory and CLI UX.

The [epilogue-tracker plugin](plugins/epilogue-tracker/) contains [Product
Experience
Design](plugins/epilogue-tracker/skills/product-experience-design/SKILL.md).
Product Experience Design connects Bedrock and Roost’s actual Epilogue Tracker
models to domain meaning and reusable component compositions, while preserving
each product’s visual identity. This repository owns its canonical source.

Install it for the configured coding agents from each product repository:

```sh
cmx source update guidelines
cmx skill install guidelines:product-experience-design --local
```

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

Copy or symlink the agents and skills you need into your project's agentic tool
configuration. Each agent is a standalone `.md` file; each skill is a
self-contained directory with a `SKILL.md`.

For details on creating your own agents, see
[agents/MAKERS.md](agents/MAKERS.md).

## Author

Stacey Vetzal — <stacey@vetzal.com>
