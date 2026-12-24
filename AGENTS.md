This is a collection of custom agents, skills, and general guidance written by Stacey Vetzal (stacey@vetzal.com).

## Baseline Quality Guidance

Standards that apply to both agents and skills in this repository.

### Frontmatter Metadata

Use the `metadata` field for versioning and authorship. This follows the
[Agent Skills specification](https://agentskills.io/specification) and keeps
frontmatter portable across agent platforms.

```yaml
metadata:
  version: "1.3.1"
  author: Stacey Vetzal
```

Write multi-line descriptions as YAML block scalars. Do not store line breaks
as literal `\n` sequences in an unquoted scalar. Colons in that form can make
the frontmatter invalid, which prevents package managers from reading the
version even when `metadata.version` is present.

```yaml
description: |
  Use this agent when working with the example tool.

  Invoke it after a logical chunk of work is complete.
```

**Version** — use semantic versioning (`MAJOR.MINOR.PATCH`):
- **MAJOR**: Breaking changes to behavior or removed guidance
- **MINOR**: New capabilities, sections, or recommendations
- **PATCH**: Corrections, clarifications, wording improvements

**Author** — use a human-readable name, not an org handle or email.

### Version Bumps on Commit

When committing changes to an agent or skill, bump its `metadata.version`
as part of the same commit. Choose the increment based on what changed:

- **PATCH** for corrections, typo fixes, clarifications
- **MINOR** for new sections, added tooling recommendations, expanded guidance
- **MAJOR** for removed sections, changed behavior, or anything that would
  break workflows relying on the previous version

Do not batch version bumps — each agent or skill modified in a commit should
have its own version incremented independently.

### Model Tags

**Avoid `model:` in frontmatter.** Model names are platform-specific and do
not transfer across agent implementations:

| Platform    | Example model value        | Meaning                        |
|-------------|----------------------------|--------------------------------|
| Claude Code | `sonnet`                   | Latest Sonnet (currently 4.6)  |
| Copilot     | `gpt-4o`, `claude-sonnet`  | Specific model family          |
| Codex       | `o3`, `o4-mini`            | OpenAI reasoning models        |
| Cursor      | `claude-3.5-sonnet`        | Pinned model version           |

Problems with `model:` tags:
- **Not portable** — `sonnet` means nothing to Codex; `o3` means nothing to Claude
- **Implicit version drift** — `sonnet` silently upgrades when Anthropic releases a new Sonnet, which may change agent behavior
- **No graceful fallback** — platforms that don't recognize the value may error or silently ignore it

If you must specify a model (e.g., a skill that requires a large context window
or specific capabilities), document the *requirement* in `compatibility` instead:

```yaml
compatibility: Requires a model with 100k+ context window
```

This lets each platform choose an appropriate model rather than hard-coding one
that only works in a single ecosystem.

### Directory and File Conventions

- Every agent and skill belongs to a plugin under `plugins/<plugin>/`, and
  every plugin is registered in `.claude-plugin/marketplace.json`
- Agent files live in `plugins/<plugin>/agents/` as individual `.md` files
- The agent `name` frontmatter field must match its filename (without `.md`)
  e.g., `name: typescript-craftsperson` lives in `typescript-craftsperson.md`
- Skills live in `plugins/<plugin>/skills/` as directories containing a `SKILL.md`
- The skill `name` frontmatter field must match its parent directory name
- See [docs/authoring-agents.md](docs/authoring-agents.md) and
  [docs/authoring-skills.md](docs/authoring-skills.md) for format details

### Repository Layout

| Path | Contents |
|------|----------|
| `.claude-plugin/` | Marketplace manifest |
| `plugins/` | Published plugins (agents and skills) |
| `intents/` | Intent records (the intent atlas): the general ones |
| `packs/` | Language packs: the intents of every language, with the checks and fixtures of those that have checks (Rust, Elixir with Phoenix, Python with uv, and TypeScript with Bun) |
| `ecosystems.toml` | Ecosystem sensors for the intent atlas |
| `checks/` | Protocol and calibration of the validators |
| `site/` | Intent atlas site generator |
| `facets/` | Authoring-time building blocks for craftsperson agents |
| `docs/` | Authoring guides and application-level conventions |

## Validators

Intent records of one language may carry `static-check` evidence
entries that name an executable validator. For a general intent, the pack of the
language names it, in `packs/<ecosystem>/pack.toml`: never add a language to a
general record. A pack holds everything of its language: `packs/<ecosystem>/intents/`,
`checks/` and `fixtures/`. An entry point is an executable file in `checks/` of the pack,
with the slug of the record as its name. The checks for Rust are in the crate
`packs/rust/checks/adherence/`, and those for Elixir and Phoenix in
`packs/elixir/checks/lib/`. Those for Python and uv are in
`packs/python/checks/lib/adherence/`, and those for TypeScript and Bun in
`packs/typescript/checks/lib/`. `checks/README.md` specifies
the layout, the invocation protocol and the verdict contract, and the README of each pack
says how its checks read code. Alloy's `assay`
(https://github.com/svetzal/alloy) runs them, so a change to the protocol needs
a change there too.

The checks for a language need only the toolchain of that language and the POSIX tools
of the system. An Elixir check needs the `elixir` command, a Rust check needs `cargo`,
a TypeScript check needs `node` or `bun`, and none of them needs Python. Write new checks
that way.

Every validator ships with a fixture of good code, which it passes or finds
nothing wrong with, and one it refutes, in the `fixtures/` of its pack, and the calibration
gate runs all of them the way the verifier would, twice, requiring identical
output:

```bash
assay calibrate --catalogue .
```

A validator change — a new check, a corrected one, a changed helper — is not
done until calibration is green. While you work, `--language rust` or a name such as
`rust/test-observable-behavior` tries fewer. Add the fixture that demonstrates the
correction in the same commit.
