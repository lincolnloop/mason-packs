"""`sentry-investigation/1`: the schema, its key and page, and `mason render-investigation`."""

import copy
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from artifacts.api import validate
from mason_sentry import investigation

from . import MASON
from .fixtures import RUN

PAGE = Path(investigation.__file__).parent / 'schemas' / 'sentry-investigation.md'
# The page's example is the fixture, so the tests and the page can't drift apart.
(EXAMPLE_TEXT,) = re.findall(r'^```json\n(.*?)^```$', PAGE.read_text(), re.DOTALL | re.MULTILINE)
EXAMPLE: dict[str, Any] = json.loads(EXAMPLE_TEXT)
INVESTIGATION_RUN: dict[str, Any] = {
    **RUN,
    'id': EXAMPLE['run'],
    'produced_by': {**RUN['produced_by'], 'skill': 'sentry-investigation'},
    'started_at': '2026-12-03T10:15:00Z',
}


def example(**changes: Any) -> dict[str, Any]:
    found = copy.deepcopy(EXAMPLE)
    found.update(changes)
    return found


class ValidateTests(unittest.TestCase):
    def test_the_example_validates(self) -> None:
        self.assertEqual(investigation.validate(EXAMPLE), [])
        self.assertEqual(validate(EXAMPLE), [])  # as mason sees it, through the pack

    def test_a_brief_with_no_finding_and_an_open_cause(self) -> None:
        found = example(
            finding=None,
            cause={'status': 'unknown', 'summary': 'Nothing in the code explains the timing.'},
            verdict='investigate',
            fix=None,
            data_needed=[{'source': 'the web logs', 'look_for': 'requests just before each event'}],
            explains=['integration/payments/callback-timeout'],
        )
        self.assertEqual(investigation.validate(found), [])

    def test_not_an_object(self) -> None:
        self.assertEqual(investigation.validate([]), ['$: must be an object, got array'])

    def test_unknown_and_missing_fields(self) -> None:
        found = example(notes='x')
        del found['next_steps']
        errors = investigation.validate(found)
        self.assertIn('$.next_steps: is required', errors)
        self.assertTrue(any(e.startswith('$.notes: is not a known field') for e in errors))

    def test_malformed_fields(self) -> None:
        found = example(
            schema='sentry-investigation/2',
            run='yesterday',
            fingerprint='missing guard',
            finding='sentry-errors/production',
            cause={'status': 'certain', 'summary': ''},
            evidence=[],
            ruled_out=[{'cause': 'x'}],
            explains=['not/a fingerprint'],
            verdict='fix',
            fix={'summary': 'x', 'files': []},
            data_needed=[{'source': 'logs'}],
            next_steps=[],
        )
        errors = '\n'.join(investigation.validate(found))
        for field in (
            '$.schema',
            '$.run',
            '$.fingerprint',
            '$.finding',
            '$.cause.status',
            '$.cause.summary',
            '$.evidence',
            '$.ruled_out[0].why',
            '$.explains[0]',
            '$.verdict',
            '$.fix.files',
            '$.data_needed[0].look_for',
            '$.next_steps',
        ):
            self.assertIn(field, errors)

    def test_code_fix_needs_a_cause_found_and_a_fix(self) -> None:
        found = example(cause={'status': 'likely', 'summary': 'Probably the cleanup.'}, fix=None)
        errors = investigation.validate(found)
        self.assertIn("$.verdict: is code_fix only when $.cause.status is 'found'", errors)
        self.assertIn('$.fix: is required when $.verdict is code_fix', errors)

    def test_evidence_status(self) -> None:
        found = example(evidence=[{'ref': 'a.py:1', 'note': 'x', 'status': 'guessed'}])
        self.assertTrue(investigation.validate(found)[0].startswith('$.evidence[0].status'))


class PageTests(unittest.TestCase):
    def test_key_is_the_fingerprint(self) -> None:
        self.assertEqual(
            investigation.key('missing-guard/shop/cancel-unknown-order-500'),
            'missing-guard.shop.cancel-unknown-order-500',
        )
        for bad in ('missing-guard/shop', 'a/b/c/d', 'A/b/c', '../b/c'):
            with self.subTest(fingerprint=bad), self.assertRaises(ValueError):
                investigation.key(bad)

    def test_body(self) -> None:
        text = investigation.body(EXAMPLE, INVESTIGATION_RUN)
        self.assertTrue(
            text.startswith(
                '**Sentry investigation: missing-guard/shop/cancel-unknown-order-500.**'
            )
        )
        self.assertIn(f'Investigates `{EXAMPLE["finding"]}`.', text)
        self.assertIn('**Verdict:** Fixable: a person may approve it for sentry-fixes.', text)
        self.assertIn('**Found.** cancel_order looks the order up', text)
        self.assertIn('- `apps/shop/views.py:88`: Order.objects.get', text)
        self.assertIn('## Ruled out', text)
        self.assertIn('Files: `apps/shop/views.py`, `apps/shop/tests/test_views.py`.', text)
        # Empty sections are left out.
        self.assertNotIn('## Also explains', text)
        self.assertNotIn('## Data that would settle it', text)

    def test_body_without_a_finding_or_fix(self) -> None:
        found = example(
            finding=None,
            cause={'status': 'unknown', 'summary': 'Not found.'},
            verdict='investigate',
            fix=None,
            data_needed=[{'source': 'the web logs', 'look_for': 'requests before each event'}],
        )
        text = investigation.body(found, INVESTIGATION_RUN)
        self.assertNotIn('Investigates', text)
        self.assertNotIn('## The fix', text)
        self.assertIn('- the web logs: requests before each event', text)
        self.assertIn('**Verdict:** Still needs analysis.', text)

    def test_manifest(self) -> None:
        kept = investigation.manifest(EXAMPLE, 'investigation.md', 'investigation.json', 'billing')
        self.assertEqual(
            kept,
            {
                'schema': 'result/1',
                'key': 'missing-guard.shop.cancel-unknown-order-500',
                'title': 'Sentry investigation: missing-guard/shop/cancel-unknown-order-500',
                'body': 'investigation.md',
                'files': ['investigation.json'],
                'category': 'billing',
            },
        )
        self.assertEqual(validate(kept), [])
        self.assertNotIn('category', investigation.manifest(EXAMPLE, 'a.md', 'a.json'))


class CommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.run_dir = Path(self._tmp.name) / 'run'
        self.run_dir.mkdir()
        self.write('run.json', INVESTIGATION_RUN)
        self.write('investigation.json', EXAMPLE)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, name: str, content: object) -> Path:
        path = self.run_dir / name
        path.write_text(json.dumps(content), encoding='utf-8')
        return path

    def render(self, *extra: str, **paths: str) -> subprocess.CompletedProcess[str]:
        where = {'output': 'investigation.md', 'manifest': 'result.json', **paths}
        return subprocess.run(
            [
                MASON,
                'render-investigation',
                str(self.run_dir / 'investigation.json'),
                '--run',
                str(self.run_dir / 'run.json'),
                '-o',
                str(self.run_dir / where['output']),
                '--manifest',
                str(self.run_dir / where['manifest']),
                *extra,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_writes_the_page_and_the_manifest(self) -> None:
        result = self.render('--category', 'billing')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            'kept as sentry-investigation/missing-guard.shop.cancel-unknown-order-500',
            result.stderr,
        )
        page = (self.run_dir / 'investigation.md').read_text()
        self.assertTrue(page.startswith('**Sentry investigation: missing-guard/'))
        kept = json.loads((self.run_dir / 'result.json').read_text())
        self.assertEqual(kept['key'], 'missing-guard.shop.cancel-unknown-order-500')
        self.assertEqual(kept['body'], 'investigation.md')
        self.assertEqual(kept['files'], ['investigation.json'])
        self.assertEqual(kept['category'], 'billing')

    def test_refuses_an_invalid_investigation(self) -> None:
        self.write('investigation.json', example(verdict='fix'))
        result = self.render()
        self.assertEqual(result.returncode, 1)
        self.assertIn('$.verdict', result.stderr)
        self.assertFalse((self.run_dir / 'result.json').exists())

    def test_refuses_another_runs_investigation(self) -> None:
        self.write('investigation.json', example(run='20261111-093000-sentry-investigation'))
        result = self.render()
        self.assertEqual(result.returncode, 1)
        self.assertIn('is from run', result.stderr)

    def test_refuses_a_page_outside_the_run(self) -> None:
        result = self.render(output='../investigation.md')
        self.assertEqual(result.returncode, 1)
        self.assertIn('is not in the run directory', result.stderr)

    def test_refuses_a_manifest_mason_wont_read(self) -> None:
        result = self.render(manifest='kept.json')
        self.assertEqual(result.returncode, 1)
        self.assertIn('result.json', result.stderr)

    def test_refuses_a_bad_category(self) -> None:
        result = self.render('--category', 'Billing Team')
        self.assertEqual(result.returncode, 1)
        self.assertIn('$.category', result.stderr)


if __name__ == '__main__':
    unittest.main()
