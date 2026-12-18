"""The pack's commands, run the way a skill runs them: as the `mason` command."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from . import MASON
from .fixtures import CHANGE, FINDING, RUN, embed


def run(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([MASON, *args], capture_output=True, text=True, cwd=cwd, check=False)


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, name: str, content: object) -> Path:
        path = self.tmp / name
        path.write_text(
            content if isinstance(content, str) else json.dumps(content), encoding='utf-8'
        )
        return path

    def test_deps_commands_need_a_glob(self) -> None:
        result = run('deps-diff', '--base', 'HEAD', cwd=self.tmp)
        self.assertEqual(result.returncode, 1)
        self.assertIn('give at least one --pip or --npm glob', result.stderr)

    def test_render_stopped(self) -> None:
        alerts = [
            {
                'number': n,
                'state': 'open',
                'dependency': {'package': {'ecosystem': 'pip', 'name': name}},
                'security_advisory': {'severity': severity},
            }
            for n, name, severity in ((7, 'pillow', 'high'), (12, 'Django', 'moderate'))
        ]
        pr_body = '\n'.join([embed(CHANGE), embed(FINDING)])
        result = run(
            'render-stopped',
            str(self.write('run.json', RUN)),
            '--pr',
            '40',
            '--pr-body',
            str(self.write('body.md', pr_body)),
            '--alerts',
            str(self.write('alerts.json', [alerts])),
            cwd=self.tmp,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('1 open alert is not covered by this PR', result.stdout)
        self.assertIn(
            '| Medium | [12](https://github.com/example/project/security/dependabot/12) | `django` |',
            result.stdout,
        )
        # pillow's alert 7 is cited by the PR's finding, so it is covered.
        self.assertNotIn('dependabot/7)', result.stdout.split('<!--')[0])


if __name__ == '__main__':
    unittest.main()
