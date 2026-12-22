# Intent records

Intent records describe falsifiable engineering guidance. The
`craftsperson/` collection contains the generalized intents. The specializations of
each language are in its pack, in `packs/<ecosystem>/intents/`, under paths that start
the same way: `craftsperson/rust/` is in `packs/rust/intents/`. A nested ecosystem is in
the pack of its language: Phoenix is in the Elixir pack, uv in the Python one, Android in
the Kotlin one and the Bun CLI in the TypeScript one. The directory
hierarchy denotes the realization hierarchy: for example,
`craftsperson/cpp-qt/` specializes the general craftsperson catalogue for
C++/Qt, while `craftsperson/python/uv/` specializes Python guidance for uv-based
projects.

Implementation models:

- [Dynamic harness notes](HARNESS.md) cover sensing, selecting, injecting, and
  retracting intents during an agent session.
- [Generic harness notes](GENERIC.md) cover compiling cross-cutting slices into
  baseline prompts and situational skills for Claude Code, Codex, OpenCode, and
  similar platforms.

## Classification

Every record participates in the intent graph through three complementary
fields:

- `category` is the record's primary, stable area of concern.
- `tags` are lightweight topical facets, including named tools and techniques.
- `relations` are typed, directed edges to other intent records.

Relationship targets use the record key `<collection>/<slug>`: the path under the
`intents/` folder that holds the record, without the `.toml` suffix. It is the same
wherever that folder is. Collections may be nested,
such as `craftsperson/python/uv`. This avoids ambiguity because the semantic
`id` field may intentionally recur in more than one collection.

```toml
category = "quality"
tags = ["static-analysis", "ruff", "warnings"]

[[relations]]
type = "specializes"
target = "craftsperson/resolve-static-analysis-findings"
```

Use `specializes` when a record makes a general intent concrete for a language,
framework, tool, or narrower operating context. Use `related-to` for a
meaningful non-hierarchical association. A record may have more than one
relationship; the graph is not a tree.

Write an ecosystem record only when the ecosystem changes what someone does: a
tool to run, a construct to use, a failure peculiar to it. A practice that has
nothing to do with the language, such as how work reaches the main line, is
said once in the general record. Copies of it under each language add nothing
and drift apart.

The same rule holds one level down. Phoenix is a specialization of Elixir, so
the Elixir records apply to a Phoenix project, and `craftsperson/elixir/phoenix/`
holds only what Phoenix changes. uv inherits from Python, Android from Kotlin,
and the Bun CLI from TypeScript. `ecosystems.toml` declares each of these pairs
with `implies`.

Categories organize the catalogue and provide large-scale landmarks in the
graph. Tags connect intents laterally. Neither replaces an explicit
relationship when one intent is a recognizable specialization of another.

## Shared reasons and broader threats

A record's `threat`, `expectation` and `tradeoff` are normally its own words. Two
things can be said about them besides, and both use a file under `claims/`.

A claim that stands on its own has a file. Its key is its path under `claims/`
without `.toml`, such as `comprehensibility/purpose`:

```toml
kind = "threat"   # threat, expectation or tradeoff
text = "A reader cannot tell what the code is for or what it means in the domain."
case_of = ["comprehensibility/understanding"]   # only on a threat
```

A threat that is one way a broader threat comes about names the broader one:

```toml
threat = "Boilerplate loops obscure intent and invite bounds mistakes."
threat_case_of = ["comprehensibility/purpose"]
```

Intents that have the same reason share its words. Each names the claim in place of
text of its own:

```toml
threat = { claim = "comprehensibility/warning-backlog-hides-defects" }
```

Sharing a claim says that the intent's old words and the claim mean the same. The
claim's file keeps the old words in a `[[reworded]]` entry, so a codebase that was
checked against them stays checked. Editing the text of a shared claim changes what
every intent that uses it asks.

Link reasons with Alloy's desktop app (`alloy-desktop`), which writes these entries
itself. After an edit by hand, run `assay validate --working-files`.

## Static-check evidence

An `evidence` entry of type `static-check` names an executable validator that
decides, from a project's source alone, whether the code holds the intent. It
carries `language` (the source language it reads) and `run` (a path relative to
the repository root, in the `checks/` of the pack) alongside the `description` and `required`
every evidence entry has. The description is what an agent sees in compiled
guidance, so it states the observable expectation the check enforces. The
validators, their protocol, and the calibration fixtures that prove each one
accepts good code and refutes bad code are documented in [checks/README.md](../checks/README.md).

A general intent has no entry that names a language. The pack of each language says how it
checks the general intents, in `packs/<ecosystem>/pack.toml`. So a new language never needs
a change to a general intent. [checks/README.md](../checks/README.md) has the form.

## Enrichment

Run the deterministic enrichment tool after adding or renaming ecosystem
records:

```bash
python3.11 site/enrich_intents.py
```

The tool inserts or replaces the classification block immediately after each
record's title. Existing prose, evidence, sources, and examples are preserved.

The generalized intent a record specializes is an editorial decision, and the
record owns it. To change it, edit the `specializes` target in the record and
run the tool, which brings the category and shared tags into line. The tool
never replaces a parent that is already there. For a record without one it
suggests a parent from keywords and prints it. Read the general intent it
suggests before you keep it: the keywords often match a word and miss the
meaning.
