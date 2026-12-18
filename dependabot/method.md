# Method: the dependabot pack

The checks this pack's workflows make, with the reason for each, so a skill that implements
them can be changed on purpose. A skill's `SKILL.md` is the operational form; this page is the
why. What holds across every workflow is in mason's `docs/method.md`.

## `dependency-upgrades`

- **Classify in this order:** already fixed → no upstream fix → **EOL line** → blocked by a
  parent's range → major bump of a direct dependency → easy. The wrong classification is the main
  risk, and the first match wins.
- **Check every alert for an EOL line.** Compare the installed release *line* against every
  `vulnerable_version_range` in the advisory. A line in no range was never patched: it is
  end-of-life, not "fixed in X". In Dependabot's UI the two look the same, for example a Django
  5.1 install with an advisory fixed only in 5.2.x. But they need different follow-up: an EOL
  line keeps generating alerts until the line changes.
- **Read the version that is actually installed** from the compiled requirements and lockfiles
  (every nested path for npm), not the alert's version field, which isn't always present.
- **Search for existing tracked work** before describing an EOL line or a major bump as new, and
  report how stale it is. Otherwise a stalled upgrade is re-described as new work every pass.
- **One commit per package**, so each one can be reverted alone.
- **Derive the tables from the resolved diff**, not the alert list. One bump can close another
  alert for free (upgrading `postcss` can move `nanoid`), and an alert can already be fixed
  before the change, in which case the change shouldn't take the credit.
- **npm:** for a direct dependency, edit `package.json` and run `npm install --package-lock-only`.
  For a transitive one, run `npm update <pkg> --package-lock-only`. If the version doesn't move,
  a parent's range is blocking it.
- **Check the tools before changing anything.** Recompile every requirements file with no
  source changed: a working toolchain reproduces them exactly. A broken virtualenv, a tool that
  won't import, or a different tool version all show up here, rather than as a half-done run.
- **Check the result of a compile, not its exit status.** A wrapper script can swallow a failed
  `pip-compile` and exit 0, leaving the source edited and the compiled file unchanged. The new
  version must be in the compiled file's diff.
- **Move a transitive pip package without pinning it** (`--upgrade-package`, through `mason
  dependency-pip-upgrade`). A pin added to force one upgrade stays long after its reason has
  gone. The compiled file's header names the project's own compile command, and a recompile
  keeps it, or every upgrade PR rewrites the headers.
- **What a run would script is a command.** An unattended session runs no interpreter or JSON
  tool of its own, so building the change, splitting the findings and taking an approved finding
  are the pack's commands, and the agent writes only what it alone can say.
- **A worktree doesn't isolate docker compose.** Compose names its project, volumes and images
  from variables the developer's shell may export, and those override `.env`. A run sets its own
  names on the command line too, and checks `docker compose config` before starting anything,
  or its tests can attach to the developer's database.
- **A run's worktree doesn't run a developer's checkout hooks.** They are set up for that
  developer's checkouts, and one that fails makes the run fail. The project's commit hooks
  still run.
- **Read the advisory's patched versions line by line.** The EOL question is whether any
  patched version is in the installed release line, not whether the vulnerable range covers it
  (it always does: that is why there is an alert).
- **Never claim a check ran when it didn't.**

## `dependency-retrospective`

- **Judge outcomes, not opinions.** A merged PR whose alerts close, a CI failure, an edit before
  merge, a revert: these are what the retrospective learns from. A reviewer's passing comment is
  context for one of them, not evidence on its own.
- **Find where the time went** before saying alerts are fixed too slowly. The fixes are
  different: run more often, review faster, plan the hard upgrade, or accept that the work
  happens elsewhere.
- **The evidence bar for changing the skill:** the same problem in at least two PRs, or one
  revert or CI failure clearly caused by the method. Anything less goes in the report, not the
  skill. A skill that changes on every complaint stops being predictable.
- **Recurrence is the signal.** A finding that was in the last retrospective and is still true
  matters more than a new one, so it is marked as recurring and raised in severity.
- **Abandonment is a judgement from several signals:** no release for a long time, a
  deprecation notice, an archived repository, alerts that never get a fix. Any one alone can be
  a finished, stable package. The report shows the signals and the options; a person decides.
- **An alert is never `#N`.** GitHub links `#N` to the project's issue or pull request with
  that number, so a report that lists alerts that way points readers at unrelated work. The
  pack links each alert to its own page, and the agent writes `alert N`.
- **Collect with a script; judge with the agent.** The agent never counts or dates anything, so
  the numbers in the report can be trusted and compared across retrospectives.
