"""What the pack reads of GitHub and keeps for itself: upgrades made by hand, and the runs that
stopped for an open upgrade PR, kept in the pack's key/value store."""

import json
import tempfile
import unittest
from pathlib import Path

from artifacts.api import is_masons_post, key_value_store
from mason_dependabot import github

from . import mason
from .fixtures import EMBEDDED, FINDING, RUN, make

REPO = FINDING['project']


class HandUpgradeTests(unittest.TestCase):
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


class StoppedRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.kept = key_value_store(REPO, 'dependabot')
        for key in self.kept.keys():
            self.kept.delete(key)

    def stop(self, run: dict, pr: int) -> str:
        """Run `render-stopped` as the skill does, for a run of the upgrades."""
        run_file = self.tmp / f'{run["id"]}.json'
        run_file.write_text(json.dumps(run), encoding='utf-8')
        alerts = self.tmp / 'alerts.json'
        alerts.write_text('[]', encoding='utf-8')
        pr_body = self.tmp / 'pr.md'
        pr_body.write_text('An upgrade PR', encoding='utf-8')
        result = mason('render-stopped', str(run_file), '--pr', str(pr),
                       '--pr-body', str(pr_body), '--alerts', str(alerts))  # fmt: skip
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_kept_in_the_packs_store_and_read_back(self) -> None:
        comment = self.stop(RUN, 40)
        later = make(
            RUN, id='20261112-093000-dependency-upgrades', started_at='2026-11-12T09:30:00Z'
        )
        self.stop(later, 41)
        self.assertTrue(is_masons_post(comment))
        self.assertNotIn(EMBEDDED, comment)
        stopped = github.stopped_runs(REPO)
        self.assertEqual(
            [(s['id'], s['pr']) for s in stopped], [(RUN['id'], 40), (later['id'], 41)]
        )
        self.assertEqual({s['outcome'] for s in stopped}, {'stopped_pr_open'})
        # The developer sees them as mason keeps them, under the pack's name.
        listed = mason('kv', 'list', '--project', REPO, '--pack', 'dependabot')
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn(f'stopped/{RUN["id"]}', listed.stdout)

    def test_the_same_run_again_replaces_its_record(self) -> None:
        self.stop(RUN, 40)
        self.stop(RUN, 41)
        self.assertEqual([s['pr'] for s in github.stopped_runs(REPO)], [41])

    def test_only_stopped_records_are_read(self) -> None:
        self.stop(RUN, 40)
        self.kept.set('stopped/20261113-093000-dependency-upgrades', {'outcome': 'done'})
        self.kept.set('stopped/not-a-record', [1, 2])
        self.kept.set('other/20261113', {'outcome': 'stopped_pr_open'})
        self.assertEqual([s['pr'] for s in github.stopped_runs(REPO)], [40])

    def test_nothing_stopped(self) -> None:
        self.assertEqual(github.stopped_runs(REPO), [])


if __name__ == '__main__':
    unittest.main()
