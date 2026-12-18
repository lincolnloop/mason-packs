"""What the dependency workflows read from GitHub, through the pack's own commands: a session has
no GitHub access of its own, so these are all it reads (mason's docs/security.md)."""

import json
import subprocess
import unittest
from datetime import UTC, datetime

from mason_dependabot import github

from . import MASON

REPO = 'example-org/example-app'
NOW = datetime(2026, 11, 20, tzinfo=UTC)


class FakeGh:
    """gh, answering each command with the JSON it is given, and recording what it was asked."""

    def __init__(self, **answers: object) -> None:
        self.answers = answers
        self.asked: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> str:
        self.asked.append(args)
        if args[0] == 'api':
            return json.dumps(self.answers.get(args[1].rsplit('/', 1)[1], {}))
        return json.dumps(self.answers.get(f'{args[0]} {args[1]}', []))


def pr(number: int, branch: str = 'dependency-upgrades-20261119') -> dict:
    return {
        'number': number,
        'title': f'Upgrade #{number}',
        'url': f'https://github.com/{REPO}/pull/{number}',
        'headRefName': branch,
        'isDraft': number == 2,
        'createdAt': '2026-11-19T09:00:00Z',
        'updatedAt': '2026-11-01T09:00:00Z' if number == 1 else None,
    }


class OpenPrsTests(unittest.TestCase):
    def test_at_the_limit_or_not(self) -> None:
        gh = FakeGh(**{'pr list': [pr(1), pr(2)]})
        found = github.open_prs(REPO, 3, NOW, gh)
        self.assertFalse(found['at_limit'])
        self.assertEqual([p['number'] for p in found['open']], [1, 2])
        self.assertEqual(found['open'][1]['draft'], True)
        self.assertEqual(found['open'][0]['branch'], 'dependency-upgrades-20261119')
        self.assertEqual(found['open'][0]['days_since_update'], 18)
        self.assertIsNone(found['open'][1]['days_since_update'])
        self.assertTrue(github.open_prs(REPO, 2, NOW, gh)['at_limit'])
        # Only the project's repository, only what mason opened.
        self.assertIn('--repo', gh.asked[0])
        self.assertEqual(gh.asked[0][gh.asked[0].index('--repo') + 1], REPO)
        self.assertEqual(gh.asked[0][gh.asked[0].index('--label') + 1], 'automation')

    def test_none_open(self) -> None:
        found = github.open_prs(REPO, 3, NOW, lambda *args: '')
        self.assertEqual(found, {'limit': 3, 'at_limit': False, 'open': []})


class TrackedWorkTests(unittest.TestCase):
    def item(self, number: int, updated: str, state: str = 'OPEN') -> dict:
        return {
            'number': number,
            'title': f'Upgrade vite #{number}',
            'state': state,
            'url': f'https://github.com/{REPO}/issues/{number}',
            'createdAt': '2026-09-01T00:00:00Z',
            'updatedAt': updated,
        }

    def test_issues_and_prs_newest_first_with_how_stale(self) -> None:
        gh = FakeGh(
            **{
                'issue list': [self.item(4, '2026-10-01T00:00:00Z')],
                'pr list': [self.item(9, '2026-11-18T00:00:00Z', 'MERGED')],
            }
        )
        found = github.tracked_work(REPO, 'vite', NOW, run_gh=gh)
        self.assertEqual(
            [(f['kind'], f['number']) for f in found], [('pull_request', 9), ('issue', 4)]
        )
        self.assertEqual(found[0]['state'], 'merged')
        self.assertEqual(found[1]['days_since_update'], 50)
        self.assertEqual(gh.asked[0][gh.asked[0].index('--search') + 1], 'vite')

    def test_before_a_date(self) -> None:
        gh = FakeGh()
        github.tracked_work(REPO, '@babel/core', NOW, '2026-10-31', gh)
        self.assertEqual(
            gh.asked[0][gh.asked[0].index('--search') + 1], '@babel/core created:<2026-10-31'
        )

    def test_a_search_qualifier_is_not_a_package(self) -> None:
        # One would widen the search past the project's repository: `repo:` is OR'd with --repo.
        gh = FakeGh()
        for name in ('vite repo:other/repo', 'repo:other/repo', '', 'a b', '../x', 'is:open'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'not a package'):
                github.tracked_work(REPO, name, NOW, run_gh=gh)
        with self.assertRaises(ValueError):
            github.tracked_work(REPO, 'vite', NOW, '31/10/2026', gh)
        self.assertEqual(gh.asked, [])


class PrCommitsTests(unittest.TestCase):
    COMMITS = {
        'labels': [{'name': 'automation'}],
        'commits': [
            {'oid': 'a' * 40, 'authoredDate': '2026-11-19T09:00:00Z', 'messageHeadline': 'Upgrade',
             'authors': [{'login': 'mason-bot'}]},
            {'oid': 'b' * 40, 'authoredDate': '2026-11-20T10:00:00Z', 'messageHeadline': 'Fix test',
             'authors': [{'login': 'someone'}]},
        ]
    }  # fmt: skip

    def gh(self) -> FakeGh:
        return FakeGh(
            **{
                'pr view': self.COMMITS,
                'b' * 40: {'files': [{'filename': 'tests/test_x.py', 'patch': '+fixed'}]},
            }
        )

    def test_the_edits_after_the_workflow_pushed(self) -> None:
        gh = self.gh()
        found = github.pr_commits(REPO, 7, 'a' * 12, gh)
        self.assertEqual([c['sha'] for c in found], ['b' * 40])
        self.assertEqual(found[0]['author'], 'someone')
        self.assertEqual(found[0]['files'], [{'path': 'tests/test_x.py', 'patch': '+fixed'}])
        self.assertEqual(gh.asked[-1], ('api', f'repos/{REPO}/commits/{"b" * 40}'))
        self.assertEqual(len(github.pr_commits(REPO, 7, run_gh=self.gh())), 2)

    def test_only_masons_own(self) -> None:
        gh = FakeGh(**{'pr view': {**self.COMMITS, 'labels': []}})
        with self.assertRaisesRegex(ValueError, 'not a pull request mason opened'):
            github.pr_commits(REPO, 7, run_gh=gh)
        self.assertEqual(len(gh.asked), 1)  # read nothing more

    def test_malformed(self) -> None:
        gh = self.gh()
        for number, after, said in (
            (0, None, 'not a pull request'),
            (7, 'HEAD~1', 'not a commit'),
            (7, 'c' * 40, "not one of #7's commits"),
        ):
            with self.subTest(after=after), self.assertRaisesRegex(ValueError, said):
                github.pr_commits(REPO, number, after, gh)


class CommandTests(unittest.TestCase):
    """The commands, as a session runs them: refused before gh runs when what they're given is
    wrong."""

    def mason(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([MASON, *args], capture_output=True, text=True, check=False)

    def test_refused(self) -> None:
        for args, said in (
            (('dependency-open-prs', '/no/such/project'), ''),
            (('dependency-tracked-work', '/no/such/project', 'vite'), ''),
            (('dependency-pr-commits', '/no/such/project', 'seven'), 'invalid int'),
        ):
            with self.subTest(args=args):
                result = self.mason(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(said, result.stderr)


if __name__ == '__main__':
    unittest.main()
