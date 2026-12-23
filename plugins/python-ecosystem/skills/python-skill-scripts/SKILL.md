---
name: python-skill-scripts
description: >
  Build, fix or review the Python command-line scripts that agent skills run, with uv
  managing each script's packages. Use this skill when creating an agent skill that needs
  Python, adding a script to a skill's scripts/ folder, wrapping a Python library, API or
  local model (MLX, Hugging Face, speech, image, music) as a command an agent can drive,
  or converting a skill script that calls python3 or pip. Also use when a skill script
  fails with ModuleNotFoundError, "python not found" or the wrong Python version, or when
  someone asks about a shared virtual environment for skills. Not for ordinary Python
  projects with a pyproject.toml: use the uv skill for those.
license: MIT
compatibility: Requires uv
metadata:
  version: "1.1.0"
  author: Stacey Vetzal
---

# Python scripts for agent skills

A skill script is one file that names its own packages. uv builds its environment on the
first run and caches it. The skill folder then works wherever it is copied, with nothing
to set up first.

Do not share a virtual environment between skills. It would force every skill onto one
set of package versions and one Python, and it would sit outside the folder that gets
copied. It would save little: uv shares package files between environments, so a second
800 MB environment used 8 MB of real disk space when measured on APFS.

## Start

1. Decide whether the skill needs a script. If an existing command does the job, document
   that command in `SKILL.md`. When a library or app has both a command and a Python
   package, prefer whichever leaves the fewest things to install and keep running.
2. Copy `assets/starter.py` and `assets/test_starter.py` into the skill's `scripts/`
   folder. Rename both for what the script does, and change the import in the test.
3. Set the packages, then lock them:

   ```bash
   uv add --script scripts/thing.py 'httpx>=0.28,<1'
   uv lock --script scripts/thing.py
   chmod +x scripts/thing.py
   ```

4. Replace the starter's example commands with your own, keeping its structure.

## Header

```python
#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["httpx>=0.28,<1"]
# ///
```

- Keep `--locked`. Without it, uv rewrites an outdated lock file during an ordinary run
  and the script moves to new versions unannounced.
- Limit Python to one minor version. An open range picks up a new Python before compiled
  packages support it.
- Commit `thing.py.lock` beside the script.
- Use the header even when `dependencies = []`. It still fixes the Python version, and
  `python3` differs from machine to machine.
- For a package that is only on GitHub, pin a tag. The lock records the exact commit:

  ```python
  # dependencies = ["thing[mlx]"]
  #
  # [tool.uv.sources]
  # thing = { git = "https://github.com/owner/thing", tag = "v1.2.0" }
  ```

In `SKILL.md`, show the script run by its path (`scripts/thing.py list`). Never write
`python3 scripts/thing.py`: that skips the header, so the packages are missing. For the
same reason, never tell the agent to run `pip install` or to activate an environment.

## Commands

An agent knows the script only through its help and its output. The `cli-ux` skill covers
command design in full. For a skill script, these matter most:

- Subcommands with plain verbs, and `--help` with a real example of each.
- `--json` puts the result on standard output. Progress and errors go to standard error.
- No prompts. An agent's shell cannot answer them.
- An error says what is wrong and what to do next, and exits with 1. A foreseeable problem
  never ends in a traceback.
- Never overwrite or delete the user's work by default. Number the outputs, or refuse
  unless `--force` is given.
- A cheap `check` command when the real work is slow or costs money. It tests every input
  that the real command would refuse.

## Code

Keep three parts in one file, in this order:

1. Decisions: functions over plain data. They validate, name, choose and convert.
2. Files and services: thin functions that read, write or call out, and turn expected
   exceptions into the script's own error type.
3. Commands: they join the other two, and hold the only `print` calls.

Import a heavy package inside the function that uses it. `--help` and `check` stay fast,
and the tests run without it.

Write a file under a temporary name and rename it when it is complete. A stopped run then
leaves no half-written file that a later command trips over.

Save results where the user will look for them, never inside the skill folder. An update
replaces that folder, and extra files there show up as local changes.

Read secrets from environment variables. Never accept one as an argument or print it.

If two skills need the same code of yours, publish it as a small versioned package that
each header lists. Do not import from another skill's folder.

## Tests

Test the decisions, with no files, network, processes or clock. If a decision cannot be
tested that way, move it out of the function that does the I/O.

```bash
cd scripts
PYTHONDONTWRITEBYTECODE=1 uv run --no-project --with pytest \
  pytest -q -p no:cacheprovider test_thing.py
uvx ruff check --no-cache --line-length 120 .
uvx ruff format --no-cache --line-length 120 .
```

The options stop pytest and Ruff leaving cache files in the skill folder. If a test needs
the script's own packages, add `--with-requirements thing.py`, which reads its header.

## Local models

- Look for model files that are already on the machine before downloading any. Use them in
  place, state the folder in the help, and accept another with `--models`.
- Check that every file the loader needs is there, configuration and tokenizer files as
  well as weights, before loading anything.
- When files are missing, download them on the first real run, after every input has been
  checked. Say the size and the folder first, and have `SKILL.md` tell the agent to give
  the user the size before that run. `check` reports what is missing and never downloads.
- Download named files at a fixed revision, with `hf download` from the script's own
  environment (list `huggingface-hub` in the header). Run it as a separate process, and
  set `HF_HUB_OFFLINE=1` in the script itself, so that no library fetches anything else.
- For public files, remove `HF_TOKEN` from that process and set
  `HF_HUB_DISABLE_IMPLICIT_TOKEN=1`. Otherwise an expired sign-in makes the download fail.
- `hf` does not resume a file that was cut off. It starts the file again and leaves the old
  part behind. Clear those parts, under a lock so that two runs do not meet, and fetch one
  file at a time so that a stop loses little.
- Check the free disk space, and refuse a custom model folder that does not exist, because
  a typing error would otherwise start a download of many gigabytes.
- Load once for all the work of one command, then exit. Add a background service only when
  loading time makes the tool unusable, because someone then has to start and stop it.
- Close model processes when the work fails or is stopped. Press Ctrl-C, and also send
  `kill -INT` to only the script's process, because a terminal signals the child processes
  as well and hides a leak.
- Save the seed, settings and inputs beside each result, so that it can be made again.
- Read the model's licence, and state in `SKILL.md` what it allows.

## Before calling it done

1. Tests and Ruff pass.
2. Each command has run for real, from a folder other than the skill's own, and you have
   opened the output and checked it.
3. You have tried the failures a user will meet: a missing file, bad input, no network, a
   run stopped halfway. Each gave a useful message.
4. If the script must not depend on some app or folder, prove it. On macOS, run it under
   `sandbox-exec` with that path denied.
5. The packages have no known vulnerabilities:

   ```bash
   uv export -q --script thing.py --format requirements-txt |
     uvx pip-audit -r /dev/stdin --disable-pip
   ```

6. `SKILL.md` gives the commands, where results are saved, what it costs in time, disk or
   money, and how to upgrade the packages. Claim only what you measured.

To upgrade later, run `uv lock --script thing.py --upgrade`, then repeat these checks.

## Publishing with cmx

- A personal skill: write it in `~/.claude/skills/<name>`, then `cmx skill adopt <name>`.
  After later edits, `cmx skill promote <name> --apply`.
- A skill others can use: add it to a plugin in the guidelines repository, push, then
  `cmx source update guidelines` and `cmx skill install <name>`.

cmx installs a copy, so check that the installed copy runs, and that its `.lock` file and
execute permission came with it.

## Converting an existing script

1. List what it imports beyond the standard library.
2. Add the header and lock file, and change every command in `SKILL.md`.
3. Run it before changing its behaviour, so that a later failure has one possible cause.

Leave a skill alone when someone else publishes it. The next update would undo the change.
