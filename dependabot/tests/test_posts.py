"""What mason put in a post on GitHub, read from the store (docs/workflows.md §8.3)."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

from artifacts import collect, embed, keep, paths, posts, results, run
from mason_dependabot import github

from . import MASON
from .fixtures import CHANGE, FINDING, RUN, SHA_A, make

REPO = FINDING['project']


class Store(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.env = dict(os.environ)
        self.minute = 0

    def tearDown(self) -> None:
        self._tmp.cleanup()
        shutil.rmtree(paths.data_home() / 'results', ignore_errors=True)
        shutil.rmtree(paths.state_home(), ignore_errors=True)

    def kept(self, finding: dict, key: str = '2026-11') -> results.Result:
        """A sentry-errors result holding one finding, as a run keeps it."""
        self.minute += 1
        now = datetime(2026, 11, 2, 9, self.minute, tzinfo=UTC)
        run_dir, _ = run.start(self.tmp / 'runs', 'sentry-errors', REPO, SHA_A, env={}, now=now)
        (run_dir / 'body.md').write_text('# Triage\n', encoding='utf-8')
        (run_dir / 'findings' / 'one.json').write_text(json.dumps(finding), encoding='utf-8')
        manifest = {
            'schema': 'result/1',
            'key': key,
            'title': 'Sentry triage',
            'body': 'body.md',
            'files': ['findings/*.json'],
        }
        (run_dir / keep.MANIFEST).write_text(json.dumps(manifest), encoding='utf-8')
        (saved,) = keep.keep(run_dir)
        return saved

    def post(self, result: results.Result) -> str:
        """The body as published on GitHub."""
        return results._posted(result, result.body() or '')


class ReaderTests(Store):
    def test_upgrade_prs_by_branch_or_by_result(self) -> None:
        line = posts.reference('dependency-upgrades', 'pr-1', RUN['id'])
        listed = [
            {'headRefName': 'dependency-upgrades-20261111-093000', 'body': 'x', 'comments': []},
            {'headRefName': 'renamed-by-hand', 'body': f'Upgrades\n\n{line}', 'comments': []},
            {'headRefName': 'someone-else', 'body': 'Unrelated', 'comments': []},
        ]
        with mock.patch.object(collect, 'gh', lambda *args: json.dumps(listed)):
            found = collect.upgrade_prs(REPO, 'dependency-upgrades', env=self.env)
        self.assertEqual(
            [pr['headRefName'] for pr in found], [p['headRefName'] for p in listed[:2]]
        )
        self.assertTrue(all('artifacts' in pr for pr in found))
        major = {'headRefName': 'dependency-major-upgrades-1', 'body': 'x', 'comments': []}
        with mock.patch.object(collect, 'gh', lambda *args: json.dumps([*listed, major])):
            both = collect.upgrade_prs(REPO, github.UPGRADE_WORKFLOWS, env=self.env)
        self.assertEqual(
            [pr['workflow'] for pr in both],
            ['dependency-upgrades', 'dependency-upgrades', 'dependency-major-upgrades'],
        )

    def test_what_open_upgrade_prs_address(self) -> None:
        other = make(FINDING, id='left-out', fingerprint='deps/pip/other')
        change = make(CHANGE, findings=[FINDING['id']])
        body = '\n'.join(embed.embed(a) for a in (change, FINDING, other))
        listed = [
            {'headRefName': 'dependency-upgrades-1', 'state': 'OPEN', 'body': body, 'comments': []},
            {'headRefName': 'dependency-upgrades-0', 'state': 'MERGED', 'body': embed.embed(
                make(CHANGE, findings=['old'])) + embed.embed(make(FINDING, id='old',
                fingerprint='deps/pip/old')), 'comments': []},
        ]  # fmt: skip
        with mock.patch.object(collect, 'gh', lambda *args: json.dumps(listed)):
            found = collect.in_open_prs(REPO, 'dependency-upgrades', env=self.env)
        self.assertEqual(found, {FINDING['fingerprint']})  # not the one left out, nor merged

    def test_upgrades_made_by_hand(self) -> None:
        django = make(
            FINDING, id='django', dependabot={**FINDING['dependabot'], 'package': 'django'}
        )
        qs = make(FINDING, id='qs', dependabot={
            **FINDING['dependabot'], 'ecosystem': 'npm', 'package': 'qs',
            'manifests': ['frontend/package-lock.json']})  # fmt: skip
        manifest = FINDING['dependabot']['manifests'][0]
        listed = [
            {'number': 1, 'url': 'u/1', 'labels': [], 'files': [{'path': manifest}]},
            {'number': 2, 'url': 'u/2', 'labels': [{'name': 'automation'}],
             'files': [{'path': 'frontend/package-lock.json'}]},
            {'number': 3, 'url': 'u/3', 'labels': [], 'files': [{'path': 'docs/index.md'}]},
        ]  # fmt: skip
        diffs = {
            '1': f'+++ b/{manifest}\n-django==5.2.17\n+django==5.2.20\n+django-filter==25.1\n',
            '2': '+    "qs": "^6.14.1",\n',
        }

        def gh(*args: str) -> str:
            return json.dumps(listed) if args[1] == 'list' else diffs.get(args[2], '')

        found = github.hand_upgrades(
            REPO, [django, qs, make(FINDING, id='none', dependabot=None)], gh
        )
        # The PR by hand moves django; the automation one and the one touching no manifest don't count.
        self.assertEqual(found, {'django': 'u/1'})

    def test_stopped_runs_are_kept_with_their_run(self) -> None:
        run_dir, record = run.start(paths.runs(REPO), 'dependency-upgrades', REPO, SHA_A, env={})
        alerts = self.tmp / 'alerts.json'
        alerts.write_text('[]', encoding='utf-8')
        pr_body = self.tmp / 'pr.md'
        pr_body.write_text('An upgrade PR', encoding='utf-8')
        result = subprocess.run(
            [MASON, 'render-stopped', str(run_dir / 'run.json'),
             '--pr', '40', '--pr-body', str(pr_body), '--alerts', str(alerts)],
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(posts.is_masons(result.stdout))
        self.assertEqual(embed.extract(result.stdout), [])
        (stopped,) = github.stopped_runs(REPO, self.env)
        self.assertEqual((stopped['id'], stopped['pr']), (record['id'], 40))
        self.assertEqual(stopped['outcome'], 'stopped_pr_open')


if __name__ == '__main__':
    unittest.main()
