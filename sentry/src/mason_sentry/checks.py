"""What the Sentry workflows need before a run: the project's Sentry settings, a token fetched
from where `[sentry-errors] sentry_token` says, and Sentry answering for the project with it.

mason runs `checks` for a project that uses the pack's workflows (`Pack.checks`): `mason doctor
--project` shows them, `mason project add` lists what isn't ready, and a run of one of the
workflows doesn't start while one fails, so a lapsed token stops a run before its session starts
(mason's docs/packs.md §9.3). A detail says what to do, never what the token is.
"""

from pathlib import Path

from artifacts import api

from . import sentry

SECTION = 'sentry-errors'
HINT = (
    "set [sentry-errors] sentry_token to where the token is kept, such as 'cmd:secret-tool "
    "lookup service sentry'"
)


def checks(project: Path, name: str) -> list[tuple[str, str]]:
    try:
        settings = api.project_settings(project, SECTION)[SECTION]
    except api.ConfigError as exc:
        first = str(exc).splitlines()[1:2] or [str(exc)]
        return [('fail', f'the Sentry settings for {name}: {first[0].lstrip("- ")}; {HINT}')]
    where = f'{settings["sentry_org"]}/{settings["sentry_project"]}'
    try:
        client = sentry.client_from_config(settings)
    except sentry.SentryError as exc:
        return [('fail', f'{exc}, for {name}')]
    try:
        client.reachable()
    except sentry.SentryError as exc:
        return [('fail', f'{exc}: check the token for {name} can read {where}')]
    return [('ok', f'Sentry answers for {where} with the token for {name}')]
