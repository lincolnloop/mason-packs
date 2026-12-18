"""What the pack checks before a run (`Pack.checks`), and how mason shows it: the settings, the
token, and Sentry answering. Sentry is a local server here; nothing leaves the machine."""

import json
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from mason_sentry import PACK, checks

from . import mason, settings_file

PROJECT = 'example-org/example-app'
TOKEN = 'not-a-real-token'


class FakeSentry(BaseHTTPRequestHandler):
    """Answers the issues endpoint for the right token, and refuses any other."""

    def do_GET(self) -> None:  # noqa: N802 (the name http.server calls)
        ok = self.headers.get('Authorization') == f'Bearer {TOKEN}'
        self.send_response(200 if ok else 401)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps([] if ok else {'detail': 'no'}).encode())

    def log_message(self, *args: Any) -> None:
        pass


class ChecksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = HTTPServer(('127.0.0.1', 0), FakeSentry)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        for args in (
            ('init', '-q', '-b', 'main'),
            ('remote', 'add', 'origin', f'git@github.com:{PROJECT}.git'),
            ('commit', '-q', '--allow-empty', '-m', 'base'),
            ('update-ref', 'refs/remotes/origin/main', 'HEAD'),
            ('symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main'),
        ):
            identity = ('-c', 'user.name=t', '-c', 'user.email=t@example.com')
            subprocess.run(['git', '-C', str(self.repo), *identity, *args], check=True)
        self.settings = settings_file(PROJECT)
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(self.settings.unlink, missing_ok=True)
        self.addCleanup(self._tmp.cleanup)

    def configure(self, **values: str) -> None:
        section = {
            'sentry_org': 'example-org',
            'sentry_project': 'example-app',
            'sentry_url': self.url,
            'sentry_token': f'cmd:cat {self.token_file}',
            **values,
        }
        lines = ['version = 2', '[sentry-errors]', *(f'{k} = {json.dumps(v)}' for k, v in
                                                       section.items() if v)]  # fmt: skip
        self.settings.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    @property
    def token_file(self) -> Path:
        """Where the test keeps the token: the settings name a command that prints it."""
        return Path(self._tmp.name) / 'sentry-token'

    def keep_token(self, token: str | None) -> None:
        if token:
            self.token_file.write_text(f'{token}\n', encoding='utf-8')
        else:
            self.token_file.unlink(missing_ok=True)

    def check(self, token: str | None = TOKEN) -> list[tuple[str, str]]:
        self.keep_token(token)
        return checks.checks(self.repo, PROJECT)

    def test_the_pack_declares_its_checks(self) -> None:
        self.assertIs(PACK.checks, checks.checks)

    def test_ok_when_sentry_answers_with_the_token(self) -> None:
        self.configure()
        self.assertEqual(
            self.check(),
            [('ok', f'Sentry answers for example-org/example-app with the token for {PROJECT}')],
        )

    def test_no_settings_says_what_to_set(self) -> None:
        ((status, detail),) = self.check()
        self.assertEqual(status, 'fail')
        self.assertIn('sentry_org', detail)
        self.assertIn('set [sentry-errors] sentry_token', detail)

    def test_no_token_setting(self) -> None:
        self.configure(sentry_token='')
        ((status, detail),) = self.check()
        self.assertEqual(status, 'fail')
        self.assertIn('sentry_token: is required', detail)

    def test_a_token_that_cant_be_fetched(self) -> None:
        self.configure()
        ((status, detail),) = self.check(token=None)
        self.assertEqual(status, 'fail')
        self.assertIn('`cat` failed with status 1', detail)

    def test_a_token_sentry_refuses(self) -> None:
        self.configure()
        ((status, detail),) = self.check(token='another-token')
        self.assertEqual(status, 'fail')
        self.assertIn('Sentry answered 401', detail)
        self.assertIn('check the token', detail)
        self.assertNotIn('another-token', detail)

    def test_sentry_unreachable(self) -> None:
        self.configure(sentry_url='http://127.0.0.1:9')
        ((status, detail),) = self.check()
        self.assertEqual(status, 'fail')
        self.assertIn('could not reach Sentry', detail)

    def test_a_token_in_the_settings_file_is_refused(self) -> None:
        self.configure(sentry_token=TOKEN)
        ((status, detail),) = self.check()
        self.assertEqual(status, 'fail')
        # mason refuses it as it reads the settings, and never repeats it.
        self.assertIn('$.sentry-errors.sentry_token: a secret is named as', detail)
        self.assertNotIn(TOKEN, detail)

    def test_the_command_reads_sentry_with_the_token_it_fetches(self) -> None:
        self.configure()
        out = Path(self._tmp.name) / 'issues.json'
        args = ('sentry-issues', str(self.repo), '--environment', 'production', '-o', str(out))
        self.keep_token(TOKEN)
        found = mason(*args)
        self.assertEqual(found.returncode, 0, found.stderr)
        self.assertEqual(json.loads(out.read_text())['issues'], [])
        self.keep_token(None)
        missing = mason(*args)
        self.assertEqual(missing.returncode, 1)
        self.assertIn('sentry_token', missing.stderr)


if __name__ == '__main__':
    unittest.main()
