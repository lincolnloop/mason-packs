"""The Sentry pack: the workflows that triage a project's errors, fix the ones a person approves,
and check that the fixes worked, with the code they need.

- `sentry-errors` triages one environment's unresolved Sentry issues into findings;
- `sentry-investigation` investigates one error whose cause the triage couldn't find
  (`sentry-investigation/1`), so the next triage can give it a verdict;
- `sentry-fixes` fixes one approved finding per run;
- `sentry-retrospective` checks whether each fix's errors stopped (`sentry-outcomes/2`).

mason adds the pack's commands and schemas to its own (artifacts/packs.py), and runs its
`checks` (a Sentry token, and Sentry answering) before a run of its workflows.
"""

from pathlib import Path

from artifacts.api import Pack

from . import checks, cli, investigation, sentry_outcomes, terms

PACK = Pack(
    name='sentry',
    requires='>=0.11,<2',
    skills=('sentry-errors', 'sentry-investigation', 'sentry-fixes', 'sentry-retrospective'),
    schemas={
        sentry_outcomes.SCHEMA: sentry_outcomes.validate,
        investigation.SCHEMA: investigation.validate,
    },
    schema_pages=Path(__file__).resolve().parent / 'schemas',
    commands=cli.register,
    change_terms=terms.CHANGES,
    checks=checks.checks,
)
