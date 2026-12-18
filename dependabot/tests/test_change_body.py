import unittest

from artifacts.api import is_masons_post, validate
from mason_dependabot import render as dependency_render

from . import render_change
from .fixtures import (
    CHANGE,
    DEPENDENCY,
    EMBEDDED,
    FINDING,
    REVIEW,
    REVIEW_FINDING,
    RUN,
    make,
)


def review_of(*findings: dict, **changes) -> dict:
    return make(REVIEW, findings=list(findings), **changes)


SUGGESTION = make(
    REVIEW_FINDING,
    id='F2',
    fingerprint='app/naming',
    severity='nit',
    title='Name',
    location={'path': 'app/views.py', 'line': 13, 'side': 'RIGHT', 'in_diff': True},
    suggestion='    extra = False',
)

OUTSIDE = make(
    REVIEW_FINDING,
    id='F3',
    fingerprint='app/model-slug',
    severity='suggestion',
    title='Slug not unique',
    location={'path': 'app/models.py', 'line': 171, 'side': 'RIGHT', 'in_diff': False},
)


class ChangeBodyTests(unittest.TestCase):
    def test_alerts_opened_after_the_assessment(self) -> None:
        unassessed = [
            {'number': 31, 'package': 'qs', 'severity': 'medium'},
            {'number': 30, 'package': 'django', 'severity': 'critical'},
        ]
        change = make(CHANGE, dependabot={'unassessed': unassessed})
        body = render_change(change, [FINDING], RUN)
        self.assertIn('## Awaiting assessment', body)
        self.assertIn('2 alerts opened after the assessment this PR was made from', body)
        self.assertLess(
            body.index('dependabot/30)'), body.index('dependabot/31)')
        )  # severest first
        self.assertIn('| [30](https://github.com/example/project/security/dependabot/30) |', body)
        self.assertNotIn('Awaiting assessment', render_change(CHANGE, [FINDING], RUN))

    def test_dependency_tables_are_derived(self) -> None:
        change = make(
            CHANGE,
            dependabot=dict(
                dependencies=[
                    {
                        'ecosystem': 'pip',
                        'package': 'pillow',
                        'before': '12.1.0',
                        'after': '13.0.0',
                        'manifests': ['requirements/base.txt'],
                        'direct': True,
                        'via': [],
                        'copy': None,
                    },
                    {
                        'ecosystem': 'pip',
                        'package': 'certifi',
                        'before': '2025.1.31',
                        'after': '2026.10.18',
                        'manifests': ['requirements/base.txt', 'requirements/dev.txt'],
                        'direct': False,
                        'via': ['requests'],
                        'copy': None,
                    },
                    {
                        'ecosystem': 'npm',
                        'package': 'qs',
                        'before': '6.16.0',
                        'after': '6.17.1',
                        'manifests': ['client/package-lock.json'],
                        'direct': False,
                        'via': ['url'],
                        'copy': 'url > qs',
                    },
                    {
                        'ecosystem': 'pip',
                        'package': 'python-discovery',
                        'before': None,
                        'after': '1.9.4',
                        'manifests': ['requirements/dev.txt'],
                        'direct': False,
                        'via': ['virtualenv'],
                        'copy': None,
                    },
                ],
                alerts={
                    'open_before': {'critical': 2, 'high': 3, 'medium': 1, 'low': 0},
                    'closed': [
                        {'number': 7, 'package': 'pillow', 'severity': 'critical'},
                        {'number': 9, 'package': 'qs', 'severity': 'medium'},
                    ],
                    'already_fixed': [],
                    'undecided': [{'number': 12, 'package': 'odd', 'severity': 'high'}],
                },
            ),
        )
        body = render_change(change, [FINDING], RUN)
        self.assertIn('| `pillow` | 12.1.0 | 13.0.0 **(major)** | `requirements/base.txt` |', body)
        self.assertIn('| `certifi` *(transitive, via requests)* | 2025.1.31 | 2026.10.18 |', body)
        self.assertIn('| `qs` *(nested copy: url > qs)* | 6.16.0 | 6.17.1 |', body)
        self.assertIn(
            '| `python-discovery` *(transitive, via virtualenv; new)* | – | 1.9.4 |', body
        )
        self.assertIn('2 of the 6 open alerts close when this merges.', body)
        self.assertIn('| Critical | 2 | 1 | 1 |', body)
        self.assertIn('| **Total** | **6** | **2** | **4** |', body)
        self.assertIn(
            'check by hand: [alert 12](https://github.com/example/project/security/dependabot/12) (odd)',
            body,
        )
        # A bare #N is an issue or pull request to GitHub, not an alert.
        self.assertNotRegex(body, r'(?<![\w/\[])#\d')

    def test_findings_left_out(self) -> None:
        eol = make(
            FINDING,
            id='deps-django',
            fingerprint='deps/pip/django',
            kind='investigate',
            title='Django 5.1 is EOL',
            dependabot={
                **DEPENDENCY,
                'package': 'django',
                'classification': 'eol',
                'fixed': None,
            },
            tracked_by=None,
        )
        vite = make(
            eol,
            id='deps-vite',
            title='Vite 5 is EOL',
            source={'process': 'dependency-upgrades', 'refs': ['dependabot#1', 'dependabot#2']},
            dependabot={**eol['dependabot'], 'package': 'vite'},
            tracked_by='https://github.com/o/r/tree/next-frontend',
        )
        broken = make(
            FINDING,
            id='deps-browserslist',
            kind='investigate',
            title='browserslist breaks the build',
            claim='The upgraded tree fails to build.',
        )
        body = render_change(CHANGE, [FINDING], RUN, [vite, eol, broken])
        section = body.split('## Not in this PR\n\n')[1].split('## Revert')[0]
        self.assertEqual(
            section,
            '**Not tracked anywhere yet** (1 alert):\n\n'
            '- **Django 5.1 is EOL** (1 alert, eol)\n\n'
            '**Left out for the reason given** (1 alert):\n\n'
            '- **browserslist breaks the build** (1 alert, easy). The upgraded tree fails to build.\n\n'
            '**Tracked in branch [`next-frontend`](https://github.com/o/r/tree/next-frontend)** (2 alerts):\n\n'
            '- **Vite 5 is EOL** (2 alerts, eol)\n\n\n',
        )
        self.assertNotIn(EMBEDDED, body)


class StoppedCommentTests(unittest.TestCase):
    def test_lists_what_the_open_pr_does_not_cover(self) -> None:
        missing = [
            {'number': 12, 'package': 'django', 'severity': 'critical'},
            {'number': 9, 'package': 'qs', 'severity': 'medium'},
        ]
        comment = dependency_render.stopped_comment(RUN, 40, missing)
        self.assertTrue(
            comment.startswith(
                '**Run `20261111-093000-dependency-upgrades` stopped without changing this PR.**'
                '\n\nStarted by systemd timer (unattended) at 2026-11-11T09:30:00Z, '
                'dependency-upgrades, mason aaaaaaaaaa'
            )
        )
        self.assertIn('2 open alerts are not covered by this PR (1 critical, 1 medium)', comment)
        self.assertIn('<summary>The 2 alerts</summary>', comment)
        self.assertIn(
            '| Critical | [12](https://github.com/example/project/security/dependabot/12) | `django` |',
            comment,
        )
        self.assertNotIn(EMBEDDED, comment)  # the record is kept with the run
        self.assertTrue(is_masons_post(comment))
        record = dependency_render.stopped_record(RUN, 40, missing)
        self.assertEqual(record['outcome'], 'stopped_pr_open')
        self.assertEqual((record['pr'], record['alerts_not_covered']), (40, [12, 9]))
        self.assertEqual(validate(record), [])

    def test_nothing_missing(self) -> None:
        self.assertIn('Every open alert is covered', dependency_render.stopped_comment(RUN, 40, []))


if __name__ == '__main__':
    unittest.main()
