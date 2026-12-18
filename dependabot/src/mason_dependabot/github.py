"""What the dependency workflows read from GitHub and the package registries."""

import json
import re
import subprocess
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from artifacts import api

from . import deps, outcomes

USER_AGENT = 'mason-retrospective'


ALERT_STATES = 'open,fixed,dismissed,auto_dismissed'


SOURCE_LABELS = ('source', 'repository', 'code', 'github', 'homepage')


# github.com/<these>/… is not a repository.
NOT_OWNERS = {'sponsors', 'orgs', 'users', 'marketplace', 'apps', 'topics', 'features'}


Fetch = Callable[[str], Any]


# The pack's name in its key/value store, and the keys of the records of runs that stopped
# for an open PR (`render-stopped`), as `stopped/<run id>`.
PACK = 'dependabot'
STOPPED = 'stopped/'
# Long enough for a year's report and its retrospective, and well under the store's limit of
# values per project, at one stopped run a day at most.
STOPPED_KEPT = timedelta(days=400)


# The workflows whose pull requests the dependency retrospective judges.
UPGRADE_WORKFLOWS = ('dependency-upgrades', 'dependency-major-upgrades')


# A package's name, as a search term: never a search qualifier (`repo:`), which would widen a
# search past the project's repository.
PACKAGE_NAME = re.compile(r'^@?[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)?$')
WORK_FIELDS = 'number,title,state,url,createdAt,updatedAt'
COMMIT = re.compile(r'^[0-9a-f]{7,40}$')


def open_prs(
    repo: str, limit: int, now: datetime, run_gh: Callable[..., str] | None = None
) -> dict[str, Any]:
    """The project's open pull requests that mason's workflows opened (they carry the
    `automation` label), and whether they are at the project's limit (`limits.open_agent_prs`):
    a workflow that opens one waits while they are. Each says how many days since it was last
    updated, so a stale one can be replaced."""
    run_gh = run_gh or api.gh
    listed = json.loads(
        run_gh(
            'pr',
            'list',
            '--repo',
            repo,
            '--label',
            'automation',
            '--state',
            'open',
            '--limit',
            '100',
            '--json',
            'number,title,url,headRefName,isDraft,createdAt,updatedAt',
        )  # fmt: skip
        or '[]'
    )
    found = [
        {
            'number': pr['number'],
            'title': pr['title'],
            'url': pr['url'],
            'branch': pr['headRefName'],
            'draft': bool(pr.get('isDraft')),
            'created_at': pr.get('createdAt'),
            'updated_at': pr.get('updatedAt'),
            'days_since_update': _days_since(pr.get('updatedAt'), now),
        }
        for pr in listed
    ]
    return {'limit': limit, 'at_limit': len(found) >= limit, 'open': found}


def tracked_work(
    repo: str,
    package: str,
    now: datetime,
    before: str | None = None,
    run_gh: Callable[..., str] | None = None,
) -> list[dict[str, Any]]:
    """The issues and pull requests in the project's repository that mention a package, newest
    first; with `before` (a date), only those opened before it. Each says how many days since it
    was last updated, so a stalled upgrade isn't described as new work. ValueError for a name
    that isn't a package's, or a date that isn't one."""
    if not PACKAGE_NAME.fullmatch(package):
        raise ValueError(f'{package!r} is not a package name')
    search = package
    if before is not None:
        search += f' created:<{datetime.strptime(before, "%Y-%m-%d").date().isoformat()}'
    run_gh = run_gh or api.gh
    found = []
    for kind, command in (('issue', 'issue'), ('pull_request', 'pr')):
        listed = json.loads(
            run_gh(
                command,
                'list',
                '--repo',
                repo,
                '--search',
                search,
                '--state',
                'all',
                '--limit',
                '50',
                '--json',
                WORK_FIELDS,
            )  # fmt: skip
            or '[]'
        )
        for item in listed:
            updated = datetime.fromisoformat(item['updatedAt'].replace('Z', '+00:00'))
            found.append(
                {
                    'kind': kind,
                    'number': item['number'],
                    'title': item['title'],
                    'state': item['state'].lower(),
                    'url': item['url'],
                    'created_at': item['createdAt'],
                    'updated_at': item['updatedAt'],
                    'days_since_update': max(0, (now - updated).days),
                }
            )
    return sorted(found, key=lambda item: item['updated_at'], reverse=True)


def pr_commits(
    repo: str, number: int, after: str | None = None, run_gh: Callable[..., str] | None = None
) -> list[dict[str, Any]]:
    """The commits of a pull request mason opened, oldest first, with what each changed; with
    `after` (the head the workflow pushed, `change.head_sha`), only the ones pushed after it: the
    edits people made before merging. ValueError for a number or commit that isn't one, a pull
    request without the `automation` label, or `after` not among its commits."""
    if number < 1:
        raise ValueError(f'#{number} is not a pull request number')
    if after is not None and not COMMIT.fullmatch(after):
        raise ValueError(f'{after!r} is not a commit')
    run_gh = run_gh or api.gh
    data = json.loads(
        run_gh('pr', 'view', str(number), '--repo', repo, '--json', 'commits,labels') or '{}'
    )
    if 'automation' not in {label.get('name') for label in data.get('labels') or []}:
        raise ValueError(f'#{number} is not a pull request mason opened (no `automation` label)')
    commits = data.get('commits') or []
    if after is not None:
        shas = [c['oid'] for c in commits]
        at = next((i for i, sha in enumerate(shas) if sha.startswith(after)), None)
        if at is None:
            raise ValueError(f"{after} is not one of #{number}'s commits")
        commits = commits[at + 1 :]
    found = []
    for commit in commits:
        detail = json.loads(run_gh('api', f'repos/{repo}/commits/{commit["oid"]}') or '{}')
        found.append(
            {
                'sha': commit['oid'],
                'authored_at': commit.get('authoredDate'),
                'author': ', '.join(
                    a.get('login') or a.get('name', '') for a in commit.get('authors') or []
                ),
                'message': commit.get('messageHeadline', ''),
                'files': [
                    {'path': f['filename'], 'patch': f.get('patch', '')}
                    for f in detail.get('files') or []
                ],
            }
        )
    return found


ASSESSMENT = 'dependency-assessment'


def continued_month(store: str, month: str) -> tuple[str, str] | None:
    """When an assessment of `month` (YYYY-MM) starts the month, the earlier month it carries on
    from and that month's issue: read from mason's store, which recorded where it published each
    one, not by searching GitHub. None when the month already has an assessment, or the last
    earlier one has no issue."""
    if api.stored_result(store, ASSESSMENT, month) is not None:
        return None
    earlier = [r for r in api.stored_results(store, ASSESSMENT) if r.key < month]
    if not earlier:
        return None
    last = max(earlier, key=lambda r: r.key)
    issues = last.published_to('issue')
    return (last.key, issues[-1]) if issues else None


def hand_upgrades(
    repo: str, findings: list[dict[str, Any]], run_gh: Callable[..., str] | None = None
) -> dict[str, str]:
    """finding id -> URL of an open pull request someone made by hand (one without the
    `automation` label) that already moves the finding's package: it changes a file beside one
    of the finding's manifests, adding a line that names the package. So an upgrade run doesn't
    duplicate it by accident."""
    run_gh = run_gh or api.gh
    listed = json.loads(
        run_gh(
            'pr',
            'list',
            '--repo',
            repo,
            '--state',
            'open',
            '--limit',
            '200',
            '--json',
            'number,url,labels,files',
        )  # fmt: skip
        or '[]'
    )
    wanted = [f for f in findings if f.get('dependabot')]
    found: dict[str, str] = {}
    for pr in listed:
        if any(label.get('name') == 'automation' for label in pr.get('labels') or []):
            continue
        changed = {f.get('path', '') for f in pr.get('files') or []}
        candidates = [f for f in wanted if _beside(changed, f['dependabot'].get('manifests', []))]
        if not candidates:
            continue
        added = _added_lines(run_gh('pr', 'diff', str(pr['number']), '--repo', repo))
        for finding in candidates:
            dependency = finding['dependabot']
            if finding['id'] not in found and _names(
                dependency['ecosystem'], dependency['package'], added
            ):
                found[finding['id']] = pr['url']
    return found


def _beside(changed: set[str], manifests: list[str]) -> bool:
    folders = {str(PurePosixPath(m).parent) for m in manifests}
    return any(str(PurePosixPath(path).parent) in folders for path in changed)


def _added_lines(diff: str) -> list[str]:
    return [
        line[1:]
        for line in diff.splitlines()
        if line.startswith('+') and not line.startswith('+++')
    ]


def _names(ecosystem: str, package: str, lines: list[str]) -> bool:
    if ecosystem == 'pip':
        # pip treats -, _ and . alike, in any case.
        pattern = re.sub(r'[-_.]+', '[-_.]+', re.escape(package).replace('\\-', '-'))
        found = re.compile(rf'(?<![A-Za-z0-9_.-]){pattern}(?![A-Za-z0-9_-])', re.IGNORECASE)
    else:
        name = re.escape(package)
        found = re.compile(rf'"(?:node_modules/)?{name}"|(?<![\w@/.-]){name}@')
    return any(found.search(line) for line in lines)


def keep_stopped(store: str, record: dict[str, Any], env: Mapping[str, str] | None = None) -> None:
    """Keep the record of a run that stopped for an open PR, in the pack's key/value store,
    where the retrospective reads it (`stopped_runs`). Raises `api.KVError`."""
    kept = api.key_value_store(store, PACK, env)
    kept.set(f'{STOPPED}{record["id"]}', record, expires=STOPPED_KEPT)


def stopped_runs(store: str, env: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """The records of the runs that stopped because a PR was still open (`keep_stopped`), in
    the order they started. Raises `api.KVError`."""
    kept = api.key_value_store(store, PACK, env)
    found = [kept.get(key) for key in kept.keys(STOPPED)]
    return [r for r in found if isinstance(r, dict) and r.get('outcome') == 'stopped_pr_open']


def all_alerts(repo: str) -> list[dict[str, Any]]:
    text = api.gh(
        'api', f'repos/{repo}/dependabot/alerts?state={ALERT_STATES}&per_page=100', '--paginate'
    )
    alerts: list[dict[str, Any]] = []
    for page in deps.json_stream(text):
        alerts.extend(page if isinstance(page, list) else [page])
    return alerts


def reverts(project: Path, main_branch: str, since: str) -> list[dict[str, Any]]:
    """Commits on the main branch that revert an upgrade commit, since `since`."""
    result = subprocess.run(
        [
            'git',
            '-C',
            str(project),
            'log',
            f'origin/{main_branch}',
            f'--since={since}',
            '--format=%H%x09%cI%x09%s',
            '--grep=^Revert "Upgrade ',
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise api.CollectError(f'git log failed: {result.stderr.strip()}')
    found = []
    for line in result.stdout.splitlines():
        sha, date, subject = line.split('\t', 2)
        found.append(
            {
                'sha': sha,
                'date': date,
                'subject': subject,
                'package': outcomes.revert_package(subject),
            }
        )
    return found


def packages_to_check(
    alerts: list[dict[str, Any]], raw_prs: list[dict[str, Any]], until: datetime | None = None
) -> list[tuple[str, str, int]]:
    """(ecosystem, package, open alerts) for every package with an open alert, or a finding in an
    upgrade PR (an EOL line or major bump left out is exactly where abandonment shows). With
    `until`, as of then, like the rest of the outcomes: the alerts open at the period's end, and
    the PRs opened before it."""
    counts: dict[tuple[str, str], int] = {}
    for alert in alerts:
        if not (outcomes.open_at(alert, until) if until else alert.get('state') == 'open'):
            continue
        package = alert['dependency']['package']
        key = (package['ecosystem'], deps.normalise(package['ecosystem'], package['name']))
        counts[key] = counts.get(key, 0) + 1
    for raw in raw_prs:
        if until and raw.get('createdAt') and api.parse_time(raw['createdAt']) >= until:
            continue
        for finding in api.artifacts_in(raw, 'finding/2'):
            dependency = finding.get('dependabot')
            if dependency:
                counts.setdefault((dependency['ecosystem'], dependency['package']), 0)
    return sorted((eco, name, n) for (eco, name), n in counts.items() if eco in ('pip', 'npm'))


def package_health(ecosystem: str, name: str, open_alerts: int, fetch: Fetch) -> dict[str, Any]:
    record: dict[str, Any] = {
        'ecosystem': ecosystem,
        'package': name,
        'latest': None,
        'latest_released_at': None,
        'deprecated': None,
        'repository': None,
        'archived': None,
        'open_alerts': open_alerts,
        'error': None,
    }
    try:
        if ecosystem == 'pip':
            record |= _pypi(fetch(f'https://pypi.org/pypi/{urllib.parse.quote(name)}/json'))
        else:
            record |= _npm(
                fetch(f'https://registry.npmjs.org/{urllib.parse.quote(name, safe="@")}')
            )
    except Exception as exc:  # any registry failure: record it, don't stop the collection
        record['error'] = f'registry: {exc}'
        return record
    owner_repo = github_repo(record['repository'])
    if owner_repo:
        try:
            info = json.loads(api.gh('api', f'repos/{owner_repo}', '--jq', '{archived: .archived}'))
            record['archived'] = bool(info.get('archived'))
        except (api.CollectError, ValueError) as exc:
            record['error'] = f'repository: {exc}'
    return record


def _pypi(data: dict[str, Any]) -> dict[str, Any]:
    info = data['info']
    latest = info['version']
    files = data.get('releases', {}).get(latest) or []
    # Prefer the links a project labels as its source over its homepage, funding or docs.
    labelled = sorted(
        (info.get('project_urls') or {}).items(),
        key=lambda item: next(
            (i for i, word in enumerate(SOURCE_LABELS) if word in item[0].lower()),
            len(SOURCE_LABELS),
        ),
    )
    urls = [*(url for _, url in labelled), info.get('home_page') or '']
    inactive = any('Development Status :: 7 - Inactive' in c for c in info.get('classifiers') or [])
    return {
        'latest': latest,
        'latest_released_at': files[0]['upload_time_iso_8601'] if files else None,
        'deprecated': 'classified as Inactive on PyPI' if inactive else None,
        'repository': next((u for u in urls if github_repo(u)), None),
    }


def _npm(data: dict[str, Any]) -> dict[str, Any]:
    latest = data['dist-tags']['latest']
    repository = data.get('repository')
    url = repository.get('url') if isinstance(repository, dict) else repository
    return {
        'latest': latest,
        'latest_released_at': data.get('time', {}).get(latest),
        'deprecated': data.get('versions', {}).get(latest, {}).get('deprecated') or None,
        'repository': url,
    }


def github_repo(url: str | None) -> str | None:
    """'owner/repo' from a GitHub URL in any of the forms registries use, else None."""
    if not url or 'github.com' not in url:
        return None
    path = url.split('github.com', 1)[1].lstrip(':/')
    parts = [p for p in path.split('/') if p]
    if len(parts) < 2 or parts[0].lower() in NOT_OWNERS:
        return None
    return f'{parts[0]}/{parts[1].removesuffix(".git")}'


def fetch_json(url: str) -> Any:
    request = urllib.request.Request(
        url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def _days_since(when: str | None, now: datetime) -> int | None:
    if not when:
        return None
    return max(0, (now - datetime.fromisoformat(when.replace('Z', '+00:00'))).days)
