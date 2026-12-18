"""What the Sentry workflows read from GitHub, through the pack's own commands: a session has no
GitHub access of its own (mason's docs/security.md)."""

import json
import unittest
from datetime import UTC, datetime

from mason_sentry import github

REPO = 'example-org/example-app'
NOW = datetime(2026, 11, 20, tzinfo=UTC)


class FakeGh:
    def __init__(self, labels: list[str], prs: list[dict] | None = None) -> None:
        self.labels, self.prs = labels, prs or []
        self.asked: list[tuple[str, ...]] = []

    def __call__(self, *args: str) -> str:
        self.asked.append(args)
        if args[:2] == ('pr', 'view'):
            return json.dumps({'labels': [{'name': name} for name in self.labels]})
        if args[:2] == ('pr', 'diff'):
            return 'diff --git a/app.py b/app.py\n+fixed\n'
        return json.dumps(self.prs)


class OpenPrsTests(unittest.TestCase):
    def test_at_the_limit_or_not(self) -> None:
        listed = [
            {'number': n, 'title': 't', 'url': 'u', 'headRefName': f'sentry-fixes-{n}'}
            for n in (1, 2)
        ]
        gh = FakeGh([], listed)
        found = github.open_prs(REPO, 2, NOW, gh)
        self.assertTrue(found['at_limit'])
        self.assertEqual([p['branch'] for p in found['open']], ['sentry-fixes-1', 'sentry-fixes-2'])
        self.assertFalse(github.open_prs(REPO, 3, NOW, gh)['at_limit'])
        self.assertEqual(gh.asked[0][gh.asked[0].index('--repo') + 1], REPO)
        self.assertEqual(gh.asked[0][gh.asked[0].index('--label') + 1], 'automation')
        self.assertFalse(github.open_prs(REPO, 1, NOW, lambda *a: '')['at_limit'])


class PrDiffTests(unittest.TestCase):
    def test_masons_own_fix(self) -> None:
        gh = FakeGh(['automation'])
        self.assertIn('+fixed', github.pr_diff(REPO, 7, gh))
        self.assertEqual(gh.asked[-1], ('pr', 'diff', '7', '--repo', REPO))

    def test_refused(self) -> None:
        gh = FakeGh(['bug'])
        with self.assertRaisesRegex(ValueError, 'not a pull request mason opened'):
            github.pr_diff(REPO, 7, gh)
        with self.assertRaisesRegex(ValueError, 'not a pull request number'):
            github.pr_diff(REPO, 0, gh)
        self.assertEqual([a[:2] for a in gh.asked], [('pr', 'view')])  # no diff read


if __name__ == '__main__':
    unittest.main()


class FindingTests(unittest.TestCase):
    """`sentry-finding`: the approved finding, taken from `mason findings` output in code, since a
    session runs no script to pick it out."""

    def test_takes_one(self) -> None:
        from mason_sentry.cli import take_finding

        from .fixtures import envelope

        finding = {
            **envelope('finding/2', 'sentry-errors'),
            'id': 'sentry-twtv3-1a2',
            'fingerprint': 'sentry/twtv3-1a2',
            'source': {'process': 'sentry-errors', 'refs': ['TWTV3-1A2']},
            'kind': 'investigate',
            'title': 'A view fails on an empty slug',
            'claim': 'The article view raises when the slug is empty.',
            'severity': 'important',
            'evidence': [{'ref': 'apps/views.py', 'note': 'no check', 'status': 'verified'}],
        }
        entries = [{'finding': {**finding, 'id': 'other'}, 'ref': 'a#1'}, {'finding': finding}]
        self.assertEqual(take_finding(entries, 'sentry-twtv3-1a2'), finding)
        self.assertEqual(take_finding([finding], 'sentry-twtv3-1a2'), finding)
        for given, said in (
            ({'finding': finding}, 'expected a JSON array'),
            ([{'finding': {**finding, 'severity': 'loud'}}], 'not a valid finding'),
            ([finding], 'no finding'),
        ):
            with self.subTest(said=said), self.assertRaisesRegex(ValueError, said):
                take_finding(given, 'nothing' if said == 'no finding' else 'sentry-twtv3-1a2')
