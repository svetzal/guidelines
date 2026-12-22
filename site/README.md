# Intent atlas site

A static visualization of the intent records in this repository, published to
GitHub Pages by `.github/workflows/pages.yml` on every push to `main` that
touches `claims/**`, `intents/**`, `packs/**` or `site/**`.

- `build.py` — stdlib-only generator (Python 3.11+). Reads every generalized
  and ecosystem-specific craftsperson intent, validates relationship targets,
  distills the catalogue fields, and injects the set as JSON into the template
  along with the vendored highlight.js bundle.
- `enrich_intents.py` — deterministic editorial classification for ecosystem
  records. It refreshes each record's category and topical/tool tags, and
  suggests a specialization edge for a record that has none. An edge already in
  a record is kept. Run it after adding, renaming or re-parenting ecosystem
  intents and review any parent it suggests.
- The catalogue's **Target language** control (also `?lang=<key>`, persisted
  across visits) drives the whole page: every general record's example pair
  renders in that language with syntax highlighting, and specialization
  records are scoped to the matching nested realization collections under
  `craftsperson/`. Following a relation into another ecosystem's record
  switches the target language.
- `claims.py` — finds the words of a threat, an expectation or a cost that an
  intent shares, which are in a file under `claims/`. The two scripts above use it.
- `records.py` — finds the intent records by key, in `intents/` and in the
  `intents/` of each pack.
- `merge_examples.py` — merges per-language example fragments
  (`<lang>.json` keyed by intent slug, values `{good, bad}`) into the
  `[examples.<lang>]` tables of the intent records. Idempotent: everything
  below the marker comment in each TOML is regenerated from the merge.
- `vendor/` — pinned highlight.js 11.11.1 (BSD-3-Clause) from cdnjs:
  the common-languages bundle plus clojure and elixir grammars. Inlined
  into the page at build time so the site stays a single self-contained
  file. Also includes D3 7.9.0 (ISC) for force simulation, SVG selection,
  dragging, and zooming.
- `template.html` — the atlas page: a full-screen force-directed relationship
  field rendered as labelled SVG elements with pan, zoom, drag, focus, and
  progressive ecosystem disclosure. A resizable, independently scrolling
  navigator stays synchronized with the graph: categories lead to generalized
  intents, specialization parents form a visible hierarchy, relationship links
  continue the traversal, and the selected record exposes the complete claim,
  evidence, and examples. An overlaid language selector filters record examples
  and persists through the `lang` query parameter. Fully self-contained (inline
  CSS/JS, no external requests), responsive, and available in light and dark
  themes. The `/*__DATA__*/` and `__BUILT__` markers are replaced at build time.
- Output lands in `_site/` (gitignored).

Build locally:

```bash
python3.11 site/build.py
open _site/index.html
```
