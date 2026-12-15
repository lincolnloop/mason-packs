import unittest
from datetime import UTC, datetime

from mason_dependabot import render as dependency_render

NOW = datetime(2026, 11, 11, 9, 30, tzinfo=UTC)


def alert(number: int, name: str, severity: str) -> dict:
    return {
        'number': number,
        'dependency': {'package': {'ecosystem': 'npm', 'name': name}},
        'security_advisory': {'severity': severity},
    }


class NotCoveredTests(unittest.TestCase):
    def test_alerts_the_open_pr_does_not_account_for(self) -> None:
        alerts = [alert(1, 'qs', 'high'), alert(2, 'vite', 'critical'), alert(3, 'url', 'low')]
        artifacts = [
            {
                'schema': 'change/2',
                'dependabot': {
                    'alerts': {'closed': [{'number': 1}], 'already_fixed': [], 'undecided': []}
                },
            },
            {'schema': 'finding/2', 'source': {'refs': ['dependabot#3']}},
        ]
        self.assertEqual(
            dependency_render.not_covered(alerts, artifacts),
            [{'number': 2, 'package': 'vite', 'severity': 'critical'}],
        )

    def test_most_severe_first(self) -> None:
        alerts = [alert(5, 'a', 'low'), alert(6, 'b', 'critical'), alert(4, 'c', 'moderate')]
        self.assertEqual(
            [a['number'] for a in dependency_render.not_covered(alerts, [])], [6, 4, 5]
        )


if __name__ == '__main__':
    unittest.main()
