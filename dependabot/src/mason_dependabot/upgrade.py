"""What an upgrade run does in code rather than by hand: move a transitive pip package, build the
change it opens a pull request for, and take the finding it acts on. A session runs no scripts of
its own (mason's docs/security.md), so a step that needs one is a command here."""

import json
import os
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from artifacts import api

from . import deps

SPEC = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9][A-Za-z0-9.+!_-]*)$')
# pip-compile writes the command that made a file in its header, from CUSTOM_COMPILE_COMMAND when
# it is set: a project's own command (`make requirements`), which a recompile must keep.
HEADER = re.compile(r'^#\s*by the following command:\s*\n#\s*\n#\s+(\S.*)$', re.MULTILINE)
# What `pip-compile` is given by the command, so an option can't name them again.
OWN_OPTIONS = ('--output-file', '-o', '--upgrade-package', '-P', '--upgrade', '-U')

Run = Callable[..., subprocess.CompletedProcess[str]]


class UpgradeError(Exception):
    pass


def pip_upgrade(
    repo: Path,
    package: str,
    compiled: Sequence[str],
    options: Sequence[str],
    run: Run = subprocess.run,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Move a pip package to `<name>==<version>` in each compiled file, without pinning it in a
    source file: `pip-compile --upgrade-package` on the `.in` file beside each, with the project's
    own `options` and its header's command kept. Checks each file, not the exit status, since a
    compile wrapper can swallow a failure. Each file's version before and after. UpgradeError
    when a file can't be compiled or doesn't end at the version."""
    match = SPEC.fullmatch(package)
    if match is None:
        raise UpgradeError(f'{package!r}: give the package as <name>==<version>')
    name, version = deps.normalise('pip', match.group(1)), match.group(2)
    if not compiled:
        raise UpgradeError('give at least one compiled file')
    if bad := [o for o in options if o.split('=', 1)[0] in OWN_OPTIONS]:
        raise UpgradeError(f'{bad[0].split("=", 1)[0]}: the command sets it')
    found = []
    for path in compiled:
        txt = (repo / path).resolve()
        if repo.resolve() not in txt.parents or txt.suffix != '.txt':
            raise UpgradeError(f'{path}: not a compiled .txt file in the repository')
        source = txt.with_suffix('.in')
        if not txt.is_file() or not source.is_file():
            raise UpgradeError(f'{path}: needs the compiled file and its .in beside it')
        before = _version(txt, path, name)
        if before is None:
            raise UpgradeError(f'{path} has no {name}: leave it out')
        if _pinned(source, name):
            raise UpgradeError(
                f'{source.relative_to(repo.resolve())} pins {name}: edit the pin there and run '
                "the project's compile command instead"
            )
        text = txt.read_text(encoding='utf-8')
        command_env = dict(os.environ if env is None else env)
        if header := HEADER.search(text):
            command_env['CUSTOM_COMPILE_COMMAND'] = header.group(1).strip()
        result = run(
            [
                'pip-compile', *options, '--upgrade-package', package,
                '--output-file', str(txt.relative_to(repo.resolve())),
                str(source.relative_to(repo.resolve())),
            ],
            cwd=repo, env=command_env, capture_output=True, text=True, check=False,
        )  # fmt: skip
        if result.returncode != 0:
            raise UpgradeError(f'pip-compile failed on {path}:\n{_cause(result.stderr)}')
        after = _version(txt, path, name)
        if after != version:
            raise UpgradeError(f'{path}: pip-compile left {name} at {after}, not {version}')
        if header and HEADER.search(txt.read_text(encoding='utf-8')) is None:
            raise UpgradeError(f"{path}: pip-compile dropped the header's command")
        found.append({'file': path, 'package': name, 'before': before, 'after': after})
    return found


def _pinned(source: Path, name: str) -> bool:
    """Whether a source file names the package itself, rather than leaving it to another."""
    for line in source.read_text(encoding='utf-8').splitlines():
        match = re.match(r'^\s*([A-Za-z0-9][A-Za-z0-9._-]*)', line.split('#', 1)[0])
        if match and deps.normalise('pip', match.group(1)) == name:
            return True
    return False


def _cause(stderr: str) -> str:
    """What went wrong, from pip-compile's output: its messages, without a traceback's frames."""
    lines = [
        line
        for line in stderr.splitlines()
        if line.strip()
        and not line.startswith((' ', 'Traceback'))
        and not line.startswith('The above exception')
    ]
    return '\n'.join(lines[-6:]) or stderr.strip()[-2000:]


def _version(txt: Path, path: str, name: str) -> str | None:
    versions = {i.version for i in deps.parse_pip(txt.read_text(encoding='utf-8'), path)
                if i.package == name}  # fmt: skip
    return versions.pop() if len(versions) == 1 else None


# The fields of a change the run writes itself; the command fills in the rest.
WRITTEN = ('findings', 'summary', 'effect', 'blast_radius', 'verified', 'not_verified', 'revert')
DERIVED = ('schema', 'project', 'produced_by', 'run', 'branch', 'head_sha', 'success_signal',
           'dependabot')  # fmt: skip


def build_change(
    notes: dict[str, Any],
    record: dict[str, Any],
    branch: str,
    head_sha: str,
    dependencies: list[dict[str, Any]],
    alerts: dict[str, Any],
    unassessed: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """A `change/2` for an upgrade PR: what the run wrote (`WRITTEN`), with what code can say
    filled in: the run and its project, the branch and the commit the PR opens at, the packages
    it moves and the alerts it closes, and its success signal, those alerts closed. UpgradeError
    when the notes miss a field or set one the command fills in, or the change is invalid."""
    if not isinstance(notes, dict):
        raise UpgradeError('the notes must be a JSON object')
    if missing := [f for f in WRITTEN if f not in notes]:
        raise UpgradeError(f'the notes need {", ".join(missing)}')
    if extra := sorted(set(notes) - set(WRITTEN)):
        said = 'filled in by the command' if set(extra) & set(DERIVED) else 'not part of a change'
        raise UpgradeError(f'the notes set {", ".join(extra)}: {said}')
    closed = sorted(a['number'] for a in alerts['closed'])
    terms: dict[str, Any] = {'dependencies': dependencies, 'alerts': alerts}
    if unassessed:
        terms['unassessed'] = unassessed
    change = {
        'schema': 'change/2',
        'project': record['project'],
        # As the run's findings carry it: the skill, and the commit of what it ran.
        'produced_by': {k: record['produced_by'][k] for k in ('skill', 'automation_sha')},
        'run': record['id'],
        'findings': notes['findings'],
        'branch': branch,
        'head_sha': head_sha,
        'summary': notes['summary'],
        'effect': notes['effect'],
        'blast_radius': notes['blast_radius'],
        'verified': notes['verified'],
        'not_verified': notes['not_verified'],
        'success_signal': {
            'kind': 'dependabot.alerts_closed',
            'refs': [f'dependabot#{n}' for n in closed],
            'check_after_days': 1,
            'description': 'The listed alerts are closed by Dependabot once the PR merges',
        },
        'revert': notes['revert'],
        'dependabot': terms,
    }
    if not closed:
        raise UpgradeError('the change closes no alert: nothing for an upgrade PR to do')
    if errors := api.validate(change):
        raise UpgradeError(f'the change is invalid: {errors[0]}')
    return change


def take_finding(entries: Any, finding_id: str) -> dict[str, Any]:
    """One finding, by id, from `mason findings` output (entries with the finding and its
    address) or an array of findings. UpgradeError when it isn't there or isn't a finding."""
    if not isinstance(entries, list):
        raise UpgradeError('expected a JSON array: `mason findings` output or findings')
    for entry in entries:
        finding = entry.get('finding', entry) if isinstance(entry, dict) else None
        if isinstance(finding, dict) and finding.get('id') == finding_id:
            if errors := api.validate(finding):
                raise UpgradeError(f'{finding_id} is not a valid finding: {errors[0]}')
            return finding
    raise UpgradeError(f'no finding {finding_id}')


def git_head(repo: Path) -> tuple[str, str]:
    """The branch checked out in `repo`, and its commit. UpgradeError when it has none."""

    def git(*args: str) -> str:
        result = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True)
        if result.returncode != 0:
            raise UpgradeError(f'git {" ".join(args)}: {result.stderr.strip()}')
        return result.stdout.strip()

    branch = git('branch', '--show-current')
    if not branch:
        raise UpgradeError(f'{repo} is not on a branch')
    return branch, git('rev-parse', 'HEAD')


def read_json(path: Path) -> Any:
    try:
        return json.loads(api.read_input(path))
    except json.JSONDecodeError as exc:
        raise UpgradeError(f'{path}: not valid JSON: {exc}') from exc
