"""What the Sentry workflows read from GitHub: the project's open pull requests and what a fix
changed. A session has no GitHub access of its own (mason's docs/security.md), so these are all it
reads; the code runs as the project's identity (`api.gh`)."""

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

from artifacts import api

LABEL = 'automation'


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
            LABEL,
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


def pr_diff(repo: str, number: int, run_gh: Callable[..., str] | None = None) -> str:
    """What a fix's pull request changed, as a diff, when mason opened it (it carries the
    `automation` label): a retrospective judges mason's own fixes. ValueError otherwise."""
    if number < 1:
        raise ValueError(f'#{number} is not a pull request number')
    run_gh = run_gh or api.gh
    data = json.loads(run_gh('pr', 'view', str(number), '--repo', repo, '--json', 'labels') or '{}')
    if LABEL not in {label.get('name') for label in data.get('labels') or []}:
        raise ValueError(f'#{number} is not a pull request mason opened (no `{LABEL}` label)')
    return run_gh('pr', 'diff', str(number), '--repo', repo)


def _days_since(when: str | None, now: datetime) -> int | None:
    if not when:
        return None
    return max(0, (now - datetime.fromisoformat(when.replace('Z', '+00:00'))).days)
