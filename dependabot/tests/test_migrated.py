"""What `mason migrate` makes of the dependency workflows' finding/1 and change/1 is what this
pack accepts: mason knows how each field moved, the pack what it holds."""

import unittest

from artifacts import migrate, validate

from .fixtures import SHA_A, envelope

OLD_FINDING = {
    **envelope('finding/1', 'dependency-assessment'),
    'id': 'dependabot-2026-11-django',
    'fingerprint': 'deps/pip/django',
    'source': {'process': 'dependency-assessment', 'refs': ['dependabot#212']},
    'kind': 'major_upgrade',
    'title': 'Django 5.1 is end-of-life',
    'claim': 'No 5.1 release fixes the advisory.',
    'severity': 'important',
    'evidence': [{'ref': 'requirements/base.txt', 'note': 'django==5.1.14', 'status': 'verified'}],
    'dependency': {
        'ecosystem': 'pip',
        'package': 'django',
        'installed': '5.1.14',
        'fixed': '5.2.8',
        'manifests': ['requirements/base.txt'],
        'classification': 'eol',
        'tracked_by': None,
    },
}
OLD_CHANGE = {
    **envelope('change/1', 'dependency-upgrades'),
    'run': '20261111-093000-dependency-upgrades',
    'findings': ['dependabot-2026-11-pillow'],
    'branch': 'dependency-upgrades-20261111-093000',
    'head_sha': SHA_A,
    'summary': 'Security upgrades',
    'effect': 'Closes 1 high alert.',
    'blast_radius': ['requirements/base.txt'],
    'verified': [{'check': 'make test', 'result': 'pass'}],
    'not_verified': [],
    'success_signal': {
        'kind': 'alerts_closed',
        'refs': ['dependabot#7'],
        'check_after_days': 1,
        'description': 'Dependabot closes alert 7',
    },
    'revert': 'Revert the PR.',
    'dependencies': [
        {'ecosystem': 'pip', 'package': 'pillow', 'before': '12.0.0', 'after': '12.1.1',
         'manifests': ['requirements/base.txt'], 'direct': True, 'via': [], 'copy': None},
    ],
    'alerts': {
        'open_before': {'critical': 0, 'high': 1, 'medium': 0, 'low': 0},
        'closed': [{'number': 7, 'package': 'pillow', 'severity': 'high'}],
        'already_fixed': [],
        'undecided': [],
    },
}  # fmt: skip


class MigratedTests(unittest.TestCase):
    def test_a_finding(self) -> None:
        new = migrate.upgrade(OLD_FINDING)
        self.assertEqual(validate(new), [])
        self.assertEqual(new['kind'], 'dependabot.major_upgrade')

    def test_a_change(self) -> None:
        new = migrate.upgrade(OLD_CHANGE)
        self.assertEqual(validate(new), [])
        self.assertEqual(new['success_signal']['kind'], 'dependabot.alerts_closed')


if __name__ == '__main__':
    unittest.main()
