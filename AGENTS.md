# AGENTS.md

Guidance for coding agents working **on** this repository. `CLAUDE.md` is a symlink to this
file. mason's own `AGENTS.md` holds for everything here; what follows is what differs.

- **Each pack is installed alone,** from its directory. So no pack imports another, and a skill
  refers only to its own pack's skills and mason's (`skill-changes`): those are the ones
  installed beside it. `tests/test_packs.py` holds every pack to this.
- **A pack imports from mason only `artifacts.api`** (mason's `docs/packs.md` §9), and so do its
  tests. What else is in mason may change in any release. Copy a small helper into the pack
  rather than reaching for one of mason's.
- **A pack's tests cover the pack, and how mason works with it:** its own functions, and its
  commands, schemas, settings and checks through the `mason` command. What mason hands a pack
  (a run record, a manifest, a finding, a post made before 0.7) is written as a fixture, in its
  documented format, not made with mason's code. mason's own code (how it renders a review,
  reads posts, posts a discussion, migrates the store) is mason's to test, not a pack's.
- **Each pack reaches its own service** (mason's `docs/packs.md` §9.3). Settings name where a
  secret is kept (`cmd:`), never the secret; the pack's code fetches it with `api.secret` when
  it calls the service, so it is never in the session's environment, and declares `Pack.checks`
  so a run doesn't start without it. A skill declares no `mason-env`.
- **GitHub is mason's to reach, and the pack's to read** (mason's `docs/security.md`). mason
  holds the access; a pack's code reads what its workflows need with `api.gh`, as the project's
  identity, in a command of its own that returns only what the skill needs (`dependency-open-prs`,
  `sentry-pr-diff`), and works out what it can in code rather than leaving it to the agent. A
  skill never runs `gh`, `git push` or `git fetch` (a session has no token, and they are
  refused): it reads with its pack's commands, comments on or closes mason's own pull requests
  with `mason pr`, and leaves pushing and publishing to mason, which fetches the project and a
  pull request's head before the run, and checks the `automation` label a published issue or
  pull request carries. What earlier runs published, it reads from mason's store
  (`StoredResult.published_to`), not by searching GitHub.
- **An unattended session runs only its pack's commands and mason's commands for a run**
  (`api.SESSION_COMMANDS`): no other pack's, and none of the person's (`approve`, `publish`).
  A skill that needs something else needs a command for it in its own pack.
  `tests/test_packs.py` holds every skill to this.
- **What a pack keeps for itself between runs** goes in its key/value store
  (`api.key_value_store`, `mason kv`): small records its code reads later, never documents
  or secrets. Anything a person reads is a result.
- **A pack declares no dependencies** unless its code needs one beyond the standard library;
  ask before adding one. It never depends on mason: its `Pack.requires` says which mason it is
  for, and equals its skills' `metadata.mason-requires`. From 0.11 that is `'>=0.11,<2'`: mason
  only adds to what packs use until 2.0 (mason's `docs/packs.md` §9.2).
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
