import unittest

from artifacts import finding

from .fixtures import DEPENDENCY, FINDING, make


def errors_for(artifact: dict) -> list[str]:
    return finding.validate(artifact)


class DependabotTermsTests(unittest.TestCase):
    """The dependabot pack's part of a finding (lib/mason_dependabot/terms.py)."""

    def test_its_kinds_need_its_block(self) -> None:
        errors = errors_for(make(FINDING, dependabot=...))
        self.assertIn('$.dependabot: is required when kind is dependabot.upgrade', errors)

    def test_only_easy_upgrades_go_into_the_pr(self) -> None:
        dependency = {**DEPENDENCY, 'classification': 'major'}
        errors = errors_for(make(FINDING, dependabot=dependency, tracked_by=None))
        self.assertTrue(
            any(
                e.startswith("$.kind: is dependabot.upgrade, but the classification is 'major'")
                for e in errors
            ),
            errors,
        )
        investigate = make(FINDING, kind='investigate', dependabot=dependency, tracked_by=None)
        self.assertEqual(errors_for(investigate), [])

    def test_a_major_upgrade_is_a_major_bump_or_an_eol_line_with_a_target(self) -> None:
        major = {**DEPENDENCY, 'classification': 'major'}
        eol = {**DEPENDENCY, 'classification': 'eol'}
        kind = 'dependabot.major_upgrade'
        for dependency in (major, eol):
            with self.subTest(dependency=dependency['classification']):
                found = make(FINDING, kind=kind, dependabot=dependency, tracked_by=None)
                self.assertEqual(errors_for(found), [])
        for dependency, message in (
            (..., '$.dependabot: is required when kind is dependabot.major_upgrade'),
            (DEPENDENCY, "$.kind: is dependabot.major_upgrade, but the classification is 'easy'"),
            ({**eol, 'fixed': None}, '$.dependabot.fixed: must name the version to move to'),
        ):
            with self.subTest(message=message):
                found = make(FINDING, kind=kind, dependabot=dependency, tracked_by=None)
                errors = errors_for(found)
                self.assertTrue(any(e.startswith(message) for e in errors), errors)

    def test_eol_needs_tracked_work_searched(self) -> None:
        dependency = {**DEPENDENCY, 'classification': 'eol', 'fixed': None}
        errors = errors_for(make(FINDING, kind='investigate', dependabot=dependency))
        self.assertTrue(any(e.startswith('$.tracked_by: is required') for e in errors), errors)

    def test_fixed_version_consistency(self) -> None:
        no_fix = {**DEPENDENCY, 'classification': 'no_fix'}
        self.assertIn(
            '$.dependabot.fixed: must be null when classification is no_fix',
            errors_for(make(FINDING, kind='external', dependabot=no_fix)),
        )
        easy_without_fix = {**DEPENDENCY, 'fixed': None}
        self.assertIn(
            '$.dependabot.fixed: must name the fixed version when classification is easy',
            errors_for(make(FINDING, dependabot=easy_without_fix)),
        )

    def test_a_malformed_block(self) -> None:
        for value in ('pillow', [], {'package': 'pillow'}):
            with self.subTest(value=value):
                errors = errors_for(make(FINDING, kind='investigate', dependabot=value))
                self.assertTrue(any(e.startswith('$.dependabot') for e in errors), errors)


if __name__ == '__main__':
    unittest.main()
