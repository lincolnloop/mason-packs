"""The Sentry workflows' commands, which mason adds to its own (packs.py)."""

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from artifacts import api
from artifacts.api import PROJECT_HELP, Refused, project_dir, validate

from . import github, investigation, render, sentry, sentry_outcomes


def register(commands: Any) -> dict[str, Callable[[argparse.Namespace], str | None]]:
    """Add the commands to mason's, and return their handlers."""
    cmd = commands.add_parser(
        'sentry-issues',
        help="a project's unresolved Sentry issues in one environment, without personal data",
    )
    cmd.add_argument('project', type=project_dir, help=PROJECT_HELP)
    cmd.add_argument('--environment', help='default: the first in [sentry-errors] environments')
    cmd.add_argument(
        '--details', type=int, default=25, help='fetch releases for the N most frequent'
    )
    cmd.add_argument('-o', '--output', type=Path, required=True)

    cmd = commands.add_parser(
        'sentry-event', help="a Sentry issue's latest event, cut down to what explains the error"
    )
    cmd.add_argument('project', type=project_dir, help=PROJECT_HELP)
    cmd.add_argument('issue', help='the issue id, or its short id (e.g. EXAMPLE-1A2)')
    cmd.add_argument('--environment')
    cmd.add_argument('-o', '--output', type=Path, required=True)

    cmd = commands.add_parser(
        'render-triage', help="a sentry-errors run's triage: its findings, by verdict"
    )
    cmd.add_argument('--environment', required=True)
    cmd.add_argument('--run', type=Path, required=True, help="the run's run.json")
    cmd.add_argument('--findings', type=Path, nargs='+', required=True)
    cmd.add_argument('-o', '--output', type=Path)

    cmd = commands.add_parser(
        'collect-sentry-outcomes', help='whether the Sentry fixes worked, as sentry-outcomes/2'
    )
    cmd.add_argument('project', type=project_dir, help=PROJECT_HELP)
    cmd.add_argument('--run', type=Path, required=True, help="the collecting run's run.json")
    cmd.add_argument(
        '--since', help='start of the period (ISO date or time); default period_days ago'
    )
    cmd.add_argument(
        '--period', help="a calendar period to cover, e.g. 2026-10 (default: the run's own)"
    )
    cmd.add_argument('-o', '--output', type=Path)

    cmd = commands.add_parser(
        'render-sentry-retrospective', help='render Sentry outcomes and findings as a report'
    )
    cmd.add_argument('outcomes', type=Path, help='collect-sentry-outcomes output')
    cmd.add_argument('--run', type=Path, required=True, help="the run's run.json")
    cmd.add_argument('--findings', type=Path, nargs='*', default=[], help='the findings files')
    cmd.add_argument('--title', action='store_true', help='print only the title')
    cmd.add_argument('-o', '--output', type=Path)

    cmd = commands.add_parser(
        'render-investigation',
        help='render a sentry-investigation/1 as its page, and write the manifest that keeps it',
    )
    cmd.add_argument('investigation', type=Path, help='the sentry-investigation/1, in the run')
    cmd.add_argument('--run', type=Path, required=True, help="the run's run.json")
    cmd.add_argument('-o', '--output', type=Path, required=True, help='the page, in the run')
    cmd.add_argument(
        '--manifest', type=Path, required=True, help="the result's manifest: <run>/result.json"
    )
    cmd.add_argument('--category', help="the label to list it under, over the workflow's own")

    cmd = commands.add_parser(
        'sentry-open-prs',
        help="the project's open pull requests mason opened, and whether they are at its limit",
    )
    cmd.add_argument('project', type=project_dir, help=PROJECT_HELP)
    cmd.add_argument('-o', '--output', type=Path)

    cmd = commands.add_parser(
        'sentry-finding', help='one finding, by id, from `mason findings` output'
    )
    cmd.add_argument('findings', type=Path, help='`mason findings` output, or findings')
    cmd.add_argument('--id', required=True, help="the finding's id")
    cmd.add_argument('-o', '--output', type=Path)

    cmd = commands.add_parser('sentry-pr-diff', help="what one of mason's fixes changed")
    cmd.add_argument('project', type=project_dir, help=PROJECT_HELP)
    cmd.add_argument('pr', type=int, help="the fix's pull request")
    cmd.add_argument('-o', '--output', type=Path)
    return {
        'sentry-issues': _sentry_issues,
        'sentry-event': _sentry_event,
        'render-triage': _render_triage,
        'collect-sentry-outcomes': _collect_sentry_outcomes,
        'render-sentry-retrospective': _render_sentry_retrospective,
        'render-investigation': _render_investigation,
        'sentry-open-prs': _open_prs,
        'sentry-pr-diff': _pr_diff,
        'sentry-finding': _finding,
    }


def _settings(project: Path) -> dict[str, Any]:
    try:
        return api.project_settings(project)
    except api.ConfigError as exc:
        raise Refused(str(exc)) from exc


def _open_prs(args: argparse.Namespace) -> str:
    settings = _settings(args.project)
    try:
        found = github.open_prs(
            settings['repo']['name'], settings['limits']['open_agent_prs'], datetime.now(UTC)
        )
    except (api.CollectError, ValueError, KeyError) as exc:
        raise Refused(str(exc)) from exc
    return json.dumps(found, indent=2) + '\n'


def _finding(args: argparse.Namespace) -> str:
    try:
        entries = json.loads(api.read_input(args.findings))
    except json.JSONDecodeError as exc:
        raise Refused(f'{args.findings}: not valid JSON: {exc}') from exc
    try:
        return json.dumps([take_finding(entries, args.id)], indent=2) + '\n'
    except ValueError as exc:
        raise Refused(str(exc)) from exc


def take_finding(entries: Any, finding_id: str) -> dict[str, Any]:
    """One finding, by id, from `mason findings` output (entries with the finding and its
    address) or an array of findings: a session runs no script to pick it out. ValueError when it
    isn't there or isn't a valid finding."""
    if not isinstance(entries, list):
        raise ValueError('expected a JSON array: `mason findings` output or findings')
    for entry in entries:
        finding = entry.get('finding', entry) if isinstance(entry, dict) else None
        if isinstance(finding, dict) and finding.get('id') == finding_id:
            if errors := validate(finding):
                raise ValueError(f'{finding_id} is not a valid finding: {errors[0]}')
            return finding
    raise ValueError(f'no finding {finding_id}')


def _pr_diff(args: argparse.Namespace) -> str:
    try:
        return github.pr_diff(_settings(args.project)['repo']['name'], args.pr)
    except (api.CollectError, ValueError, KeyError) as exc:
        raise Refused(str(exc)) from exc


def _sentry_settings(project_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        config = api.project_settings(project_dir, 'sentry-errors')
    except api.ConfigError as exc:
        raise Refused(str(exc)) from exc
    return config, config['sentry-errors']


def _sentry_issues(args: argparse.Namespace) -> None:
    _, settings = _sentry_settings(args.project)
    environment = args.environment or settings['environments'][0]
    client = sentry.client_from_config(settings)
    try:
        issues = client.unresolved(environment, f'{settings["period_days"]}d')
        for index, issue in enumerate(issues[: args.details]):
            issues[index] = sentry.with_detail(issue, client.issue(issue['id'], environment))
    except (sentry.SentryError, KeyError, ValueError) as exc:
        raise Refused(str(exc)) from exc
    result = {
        'environment': environment,
        'period_days': settings['period_days'],
        'fetched_at': f'{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}',
        'issues': issues,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8'
    )
    print(
        f'{len(issues)} unresolved issues in {environment} saved to {args.output}', file=sys.stderr
    )


def _sentry_event(args: argparse.Namespace) -> None:
    _, settings = _sentry_settings(args.project)
    client = sentry.client_from_config(settings)
    try:
        issue_id = args.issue if args.issue.isdigit() else client.by_short_id(args.issue)
        event = client.latest_event(issue_id, args.environment)
    except (sentry.SentryError, KeyError, ValueError) as exc:
        raise Refused(str(exc)) from exc
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(event, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'latest event of {args.issue} saved to {args.output}', file=sys.stderr)


def _render_triage(args: argparse.Namespace) -> str:
    (record,) = api.load_artifacts(args.run, schema='run/1')
    findings = [f for path in args.findings for f in api.load_artifacts(path, schema='finding/2')]
    try:
        return render.triage_body(args.environment, findings, record)
    except ValueError as exc:
        raise Refused(str(exc)) from exc


def _collect_sentry_outcomes(args: argparse.Namespace) -> str:
    (record,) = api.load_artifacts(args.run, schema='run/1')
    try:
        resolved = api.resolve_project(args.project)
        for section in ('sentry-errors', 'sentry-fixes', 'sentry-retrospective'):
            api.require_settings(resolved, section)
    except api.ConfigError as exc:
        raise Refused(str(exc)) from exc
    config = resolved.config
    settings, retro = config['sentry-errors'], config['sentry-retrospective']
    since, until = api.period(args, retro['period_days'])
    policy = {
        'quiet_after_days': config['sentry-fixes']['quiet_after_days'],
        'deploy_grace_hours': retro['deploy_grace_hours'],
        'stale_pr_after_days': config['limits']['stale_after_days'],
    }
    try:
        result = sentry_outcomes.collect(
            config['repo']['name'],
            record,
            since,
            until,
            policy,
            settings,
            sentry.client_from_config(settings),
            store=api.store_name(args.project, config['repo']['name']),
        )
    except (api.CollectError, sentry.SentryError, ValueError, KeyError) as exc:
        raise Refused(str(exc)) from exc
    errors = validate(result)
    if errors:
        raise Refused('\n'.join(['the collected outcomes are invalid:', *errors]))
    return json.dumps(result, indent=2, ensure_ascii=False) + '\n'


def _render_sentry_retrospective(args: argparse.Namespace) -> str:
    (collected,) = api.load_artifacts(args.outcomes, schema=sentry_outcomes.SCHEMA)
    if args.title:
        return render.sentry_retrospective_title(collected) + '\n'
    (record,) = api.load_artifacts(args.run, schema='run/1')
    if collected['run'] != record['id']:
        raise Refused(f'the outcomes are from run {collected["run"]!r}, not {record["id"]!r}')
    findings = [f for path in args.findings for f in api.load_artifacts(path, schema='finding/2')]
    try:
        return render.sentry_retrospective_body(collected, findings, record)
    except ValueError as exc:
        raise Refused(str(exc)) from exc


def _render_investigation(args: argparse.Namespace) -> None:
    (record,) = api.load_artifacts(args.run, schema='run/1')
    (found,) = api.load_artifacts(args.investigation, schema=investigation.SCHEMA)
    if found['run'] != record['id']:
        raise Refused(f'the investigation is from run {found["run"]!r}, not {record["id"]!r}')
    run_dir = args.run.resolve().parent
    files: dict[str, str] = {}
    for name, path in (('-o', args.output), ('investigation', args.investigation)):
        try:
            files[name] = path.resolve().relative_to(run_dir).as_posix()
        except ValueError:
            raise Refused(f'{name}: {path} is not in the run directory, {run_dir}') from None
    if args.manifest.resolve() != run_dir / 'result.json':
        raise Refused(f'--manifest: the run keeps its result from {run_dir / "result.json"}')
    kept = investigation.manifest(found, files['-o'], files['investigation'], args.category)
    errors = api.validate(kept)
    if errors:
        raise Refused('\n'.join(['the manifest is invalid:', *errors]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(investigation.body(found, record), encoding='utf-8')
    args.manifest.write_text(json.dumps(kept, indent=2) + '\n', encoding='utf-8')
    print(
        f'{kept["title"]} will be kept as {investigation.WORKFLOW}/{kept["key"]}', file=sys.stderr
    )
