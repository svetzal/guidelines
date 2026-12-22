# The Python pack

What the catalogue has for Python and uv: the intents of the language and the tool, the
validators that decide from source whether a project holds them, and the fixtures that
prove the validators. It needs Python 3.11 or newer, no package, and nothing of another
language. It checks no general intent yet, so it has no `pack.toml`.

[checks/README.md](../../checks/README.md) has the protocol that every validator follows,
and says how to add one and how to calibrate.

## Layout

```
packs/python/
  intents/               the intents that are Python's and uv's own
  checks/<slug>.py       one executable entry point per validator
  checks/lib/adherence/  one plain package behind them, standard library only
    predicates.py        the traversals checks share: symbol use, containment,
                         construct shape, declared tool config
    checks.py            the checks, one per intent, and the CHECKS map from intent
                         key to check
    workspace.py         a finished workspace partitioned into production and test
                         modules
    runner.py            the shared entry: parse the protocol arguments, run one
                         check, print one verdict
  fixtures/<set>/        what the validators are proven on
```

An entry point puts `checks/lib/` on `sys.path` and calls `runner.main(<intent key>)`. It
writes no bytecode, because the verifier can run it from a copy of a pinned revision.

## Fixtures

Two sets are the reference solution (`pass/`) and the untouched skeleton (`fail/`) of a
context-mixer benchmark exercise:

- `fx-settlement/`: 8 validators (structure, naming, typing). `pass/` 8 of 8 followed,
  `fail/` none applicable.
- `probe-fanout/`: 8 validators (concurrency and resource lifetime). `pass/` 7 of 8
  followed, and `interface-checked-mocks` finds only `AsyncMock`s, which it cannot judge.
  `fail/` none applicable.

The two skeletons hold one lookup function and no tests, so they do nothing wrong and
raise no question. The validators are refuted in the other sets, which each pin one
behaviour of the checks:

- `no-rule-pattern/`: the checks that need `business_rule_pattern` or `blocking_symbols`
  say so when a project states none.
- `mock-interfaces/`: a mock with the interface it stands for, and one without.
- `absent-conditions/`: in `absent/`, small scripts that raise none of the questions the
  checks ask. In `open/`, code that raises them and has no fault a check can find. In
  `fail/`, a fault for each check but the one on mocks, which `mock-interfaces/` refutes.
