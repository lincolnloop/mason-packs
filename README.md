# mason-packs

The packs for [mason](https://github.com/lincolnloop/mason): each adds workflows for one service,
their skills and the code only they need. mason is the tool manager; these are the tools. Install
only the packs for the services your projects use.

| Pack | Workflows | What they do |
|---|---|---|
| `dependabot` | `dependency-assessment`, `dependency-upgrades`, `dependency-major-upgrades`, `dependency-report`, `dependency-retrospective` | classify Dependabot alerts, open the upgrade pull requests, report on them monthly, and learn from what happened to the upgrades |
| `sentry` | `sentry-errors`, `sentry-investigation`, `sentry-fixes`, `sentry-retrospective` | triage unresolved Sentry errors, investigate the ones whose cause isn't clear, fix the ones a person approves, and check whether the fixes worked |
| `code-review` | `code-review`, `code-review-retrospective` | review pull requests, and learn from what people did with the findings |

Each pack's `method.md` gives the reasons for its workflows' checks, and its
`settings.example.toml` every setting they take. The `dependabot` pack's `design.md` describes
what decides its reports' content, and a proposal for controlling it.

The `dependabot` pack upgrades projects whose dependencies are locked with pip-compile
requirements files or npm lockfiles; a project locked with uv, Poetry, Pipenv, Yarn or pnpm
isn't upgraded, and `mason project add` names the lockfiles it won't read.

## Installing

Install mason first (its README). Then, for each pack, its code and its skills from the same tag
as mason: mason-packs is tagged with each mason release it works with, starting with `v0.9.0`.
From `v0.11.0` the packs work with every mason from 0.11 to before 2.0: 0.11 is when a session
stopped reaching GitHub itself (mason's `docs/security.md`), and the skills read it through `mason
gh`.

```sh
mason pack install 'git+https://github.com/lincolnloop/mason-packs@<tag>#subdirectory=sentry'
mason skills install https://github.com/lincolnloop/mason-packs/tree/<tag>/sentry
mason doctor
```

`mason doctor` checks each pack works with the mason installed. A pack stays installed when mason
is upgraded; `mason pack list` shows them, `mason pack remove <name>` removes one.

## Credentials

GitHub is mason's: a project acts as its group's identity (mason's `docs/security.md`), and a
workflow's session reaches GitHub only through mason: its pack's commands, which read what the
workflow needs as the project's identity, `mason pr` on mason's own pull requests, and
publishing. An unattended session may run its own pack's commands and mason's commands for a run,
and nothing else of mason's.
Every other service is reached by its pack, with a secret its code fetches when it calls the
service, from where the project's settings say it is kept (`cmd:`), so the secret is never in the
session's environment. `mason doctor --project <project>` runs each pack's checks, and a run
doesn't start while one fails.

- **sentry:** a Sentry personal auth token with the `event:read` scope. Keep it in the keyring
  (`secret-tool store --label 'Sentry' service sentry`), and name it in the project's settings:
  `[sentry-errors] sentry_token = 'cmd:secret-tool lookup service sentry'`. A token in a
  variable (`env:`) is not read: every session mason starts would have it.
- **dependabot** and **code-review** need nothing beyond GitHub.

## Layout

```
<pack>/pyproject.toml             the package, `mason-<pack>`, found by its `mason.packs` entry point
<pack>/src/mason_<pack>/          its commands, schemas (with their pages) and code
<pack>/skills/<workflow>/         its skills, with each workflow's settings.toml
<pack>/method.md                  the reasons for its workflows' checks
<pack>/design.md                  where there is one: a proposal for changing the pack, and why
<pack>/settings.example.toml      its workflows' settings, every key set
<pack>/tests/                     its tests
tests/                            the checks every pack is held to
pyproject.toml, uv.lock           the development workspace: mason and every pack
```

How to write a pack is mason's `docs/packs.md`.

## Developing

The root is a uv workspace with mason, at the version the packs are tested with, and every pack
installed editable:

```sh
uv sync
for pack in dependabot sentry code-review; do
  uv run --locked python -m unittest discover -s $pack/tests -t $pack
done
uv run --locked python -m unittest discover -s tests -t .
ruff check . && ruff format --check .
```

To work against a mason checkout instead, point `[tool.uv.sources] mason` at it
(`{ path = '../mason', editable = true }`) without committing the change.
