# AGENTS.md

Guidance for coding agents working **on** this repository. `CLAUDE.md` is a symlink to this
file. mason's own `AGENTS.md` holds for everything here; what follows is what differs.

- **Each pack is installed alone,** from its directory. So no pack imports another, and a skill
  refers only to its own pack's skills and mason's (`assessment`, `notes`, `skill-changes`):
  those are the ones installed beside it. `tests/test_packs.py` holds every pack to this.
- **A pack imports from mason only `artifacts.api`** (mason's `docs/packs.md` §9). What else is
  in mason may change in any release. Copy a small helper into the pack rather than reaching
  for one of mason's.
- **A pack declares no dependencies** unless its code needs one beyond the standard library;
  ask before adding one. It never depends on mason: its `Pack.requires` says which mason it is
  for, and equals its skills' `metadata.mason-requires`.
- **A skill that changes bumps its `version`;** a skill that starts using a new mason command or
  field raises its `mason-requires` lower bound, and the pack's `requires` with it.
- **A schema change bumps its version** and updates every skill that reads or writes it, and its
  page in `src/mason_<pack>/schemas/`, whose JSON examples are run as tests. **Results are never
  migrated:** a report records what a run found, so a new format or content comes from running
  the workflow again, and only when needed. A command given a result in a version it no longer
  reads says to run the workflow again; it doesn't convert it. Expect the output to change:
  simpler reports are welcome.
- **Keep `method.md` and `settings.example.toml` current** with the skills: a retrospective's
  lessons arrive as pull requests to them (mason's `skill-changes`).
- **Nothing project-specific, and nothing confidential:** examples use neutral names
  (`example-org/example-app`), never a real project's repository, issues or branches.
- **Every script has tests** beside it in `<pack>/tests/`, covering malformed input as well as
  the happy path.

Style: single quotes, 100-character lines, explicit type hints, ruff for lint and format.

## Commands

- A pack's tests: `uv run --locked python -m unittest discover -s <pack>/tests -t <pack>`
- The checks every pack is held to: `uv run --locked python -m unittest discover -s tests -t .`
- Lint and format: `ruff check . && ruff format --check .`
- mason, with every pack: `uv run mason <command>` (for instance `uv run mason doctor`)
- After changing dependencies in a `pyproject.toml`: `uv lock`, and commit `uv.lock` with it.

Commit messages explain why. The diff shows what.
