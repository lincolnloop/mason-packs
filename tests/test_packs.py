"""What holds for every pack here, checked as mason sees the packs: its code and tests use only
mason's API, it is declared where mason finds it, its skills follow mason's rules for workflow
skills, and mason loads it. Nothing here reaches into mason: what mason makes of a pack is read
from the `mason` command (mason's docs/packs.md §8)."""

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

from artifacts.api import SESSION_COMMANDS, Pack, validate

from . import HOME

ROOT = Path(__file__).resolve().parent.parent
PACKS = sorted(p.parent for p in ROOT.glob('*/pyproject.toml'))
SKILLS = sorted(ROOT.glob('*/skills/*/SKILL.md'))
MASON = str(Path(sys.executable).parent / 'mason')
JSON_BLOCK = re.compile(r'^```json\n(.*?)^```$', re.DOTALL | re.MULTILINE)
REQUIRES = re.compile(r"^\s*mason-requires: '([^']+)'$", re.MULTILINE)


def mason(*args: str) -> subprocess.CompletedProcess[str]:
    """The `mason` command, with every pack's skills installed beside mason's."""
    env = {**os.environ, 'MASON_SKILLS_PATH': os.pathsep.join(str(p / 'skills') for p in PACKS)}
    return subprocess.run([MASON, *args], capture_output=True, text=True, env=env, check=False)


def declared() -> dict[str, Pack]:
    """Each pack, loaded from the entry point mason finds it by."""
    found = {}
    for point in entry_points(group='mason.packs'):
        if (ROOT / point.name).is_dir():
            found[point.name] = point.load()
    return found


def git(repo: Path, *args: str) -> None:
    identity = ('-c', 'user.name=t', '-c', 'user.email=t@example.com')
    subprocess.run(['git', '-C', str(repo), *identity, *args], check=True)


class CodeTests(unittest.TestCase):
    def test_a_pack_and_its_tests_use_only_the_api(self) -> None:
        files = [
            *ROOT.glob('*/src/mason_*/*.py'),
            *ROOT.glob('*/tests/*.py'),
            *ROOT.glob('tests/*.py'),
        ]
        for path in sorted(files):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module]
                    if node.module == 'artifacts':
                        names = [f'artifacts.{alias.name}' for alias in node.names]
                else:
                    continue
                for name in names:
                    with self.subTest(module=str(path.relative_to(ROOT)), imports=name):
                        if name.split('.')[0] == 'artifacts':
                            self.assertEqual(name, 'artifacts.api')
                        # One pack never imports another: each is installed on its own.
                        own = f'mason_{path.relative_to(ROOT).parts[0].replace("-", "_")}'
                        if name.startswith('mason_'):
                            self.assertEqual(name.split('.')[0], own)

    def test_each_pack_is_declared(self) -> None:
        packs = declared()
        for directory in PACKS:
            with self.subTest(pack=directory.name):
                config = tomllib.loads((directory / 'pyproject.toml').read_text())
                self.assertEqual(config['project']['dependencies'], [])  # never mason itself
                (name,) = config['project']['entry-points']['mason.packs']
                self.assertEqual(name, directory.name)
                pack = packs[name]
                self.assertEqual(pack.name, name)
                shipped = sorted(p.name for p in (directory / 'skills').iterdir())
                self.assertEqual(sorted(pack.skills), shipped)
                # The pack states the mason versions every one of its skills states.
                stated = {
                    match
                    for path in (directory / 'skills').glob('*/SKILL.md')
                    for match in REQUIRES.findall(path.read_text(encoding='utf-8'))
                }
                self.assertEqual(stated, {pack.requires})


class MasonTests(unittest.TestCase):
    """What mason makes of the packs and their skills, as `mason doctor` and `mason config`
    report it."""

    @classmethod
    def setUpClass(cls) -> None:
        doctor = mason('doctor', '--json')
        cls.lines = {
            check['name']: check['status'] for check in json.loads(doctor.stdout)['checks']
        }

    def test_mason_loads_every_pack(self) -> None:
        for directory in PACKS:
            with self.subTest(pack=directory.name):
                self.assertEqual(self.lines.get(f'pack {directory.name}'), 'ok')

    def test_every_skill_works_with_this_mason(self) -> None:
        for path in SKILLS:
            with self.subTest(skill=path.parent.name):
                self.assertEqual(self.lines.get(f'skill {path.parent.name}'), 'ok')

    def test_doctor_finds_nothing_wrong_with_the_packs(self) -> None:
        # The only failures are this test's missing logins, which aren't the packs'.
        wanting = {name for name, status in self.lines.items() if status != 'ok'}
        self.assertLessEqual(wanting, {'gh auth', 'claude auth'})

    def test_each_packs_example_settings_are_its_workflows_and_valid(self) -> None:
        for directory in PACKS:
            example = directory / 'settings.example.toml'
            text = example.read_text(encoding='utf-8')
            with self.subTest(pack=directory.name), tempfile.TemporaryDirectory() as tmp:
                sections = set(tomllib.loads(text))
                shipped = {p.name for p in (directory / 'skills').iterdir()}
                self.assertLessEqual(sections, shipped)
                project = f'example-org/{directory.name}'
                settings = HOME / 'config' / 'mason' / 'projects' / f'{project}.toml'
                settings.parent.mkdir(parents=True, exist_ok=True)
                settings.write_text(f'version = 2\n{text}', encoding='utf-8')
                self.addCleanup(settings.unlink)
                repo = Path(tmp)
                git(repo, 'init', '-q', '-b', 'main')
                git(repo, 'remote', 'add', 'origin', f'git@github.com:{project}.git')
                git(repo, 'commit', '-q', '--allow-empty', '-m', 'base')
                git(repo, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
                git(repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main')
                checked = mason('config', str(repo))
                self.assertEqual(checked.returncode, 0, checked.stderr)
                self.assertNotIn('error', checked.stderr)


class SkillTests(unittest.TestCase):
    def test_every_skill_reads_others_text_as_data(self) -> None:
        for path in SKILLS:
            with self.subTest(skill=path.parent.name):
                self.assertRegex(path.read_text(), r'(as data|are data|is data)')

    def test_another_skill_is_one_installed_beside_it(self) -> None:
        # A pack is installed on its own: a skill refers only to its own pack's skills, and to
        # those mason installs with itself.
        masons = {'skill-changes'}
        for path in SKILLS:
            pack = path.parent.parent
            for name in re.findall(r'\.\./([a-z0-9-]+)/SKILL\.md', path.read_text()):
                with self.subTest(skill=path.parent.name, refers_to=name):
                    self.assertTrue(name in masons or (pack / name).is_dir())

    def test_github_only_through_mason(self) -> None:
        # A session has no GitHub token, and gh and git's network commands are refused (mason's
        # docs/security.md): a skill reads with its pack's commands, and mason fetches, pushes and
        # publishes. Only a line saying so may name them.
        direct = re.compile(r'(?<!mason )\bgh (issue|pr|api|label|repo|search|release|run)\b')
        network = re.compile(r'\bgit (-C \S+ )?(push|fetch|pull|clone|ls-remote)\b')
        for path in SKILLS:
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                said = 'refused' in line or "mason's to reach" in line
                with self.subTest(skill=path.parent.name, line=number):
                    if not said:
                        self.assertIsNone(direct.search(line), line)
                        self.assertIsNone(network.search(line), line)
                    # mason's commands take --project: --repo, its old name, is gone in 0.10.
                    if re.search(r'\bmason (publish|results|approve|dismiss|run|kv|pr)\b', line):
                        self.assertNotIn('--repo', line)

    def test_a_skill_runs_only_the_mason_commands_its_session_may(self) -> None:
        # An unattended session may run its own pack's commands and mason's commands for a run
        # (`api.SESSION_COMMANDS`), and no others: not another pack's, nor the person's.
        # `mason publish` is run only once a person has confirmed, interactively.
        person = ('publish',)
        for pack_dir in PACKS:
            pack = declared()[pack_dir.name]
            own = (
                sorted(pack.commands(argparse.ArgumentParser().add_subparsers()))
                if pack.commands
                else []
            )
            allowed = (*SESSION_COMMANDS, *own, *person)
            for path in sorted(pack_dir.glob('skills/*/SKILL.md')):
                text = path.read_text(encoding='utf-8')
                for block in re.findall(r'^```sh\n(.*?)^```$', text, re.DOTALL | re.MULTILINE):
                    for line in block.splitlines():
                        command = line.strip().split('&& ')[-1]
                        if not command.startswith('mason '):
                            continue
                        with self.subTest(skill=path.parent.name, line=command):
                            self.assertTrue(
                                any(command.startswith(f'mason {name} ') for name in allowed),
                                command,
                            )

    def test_no_skill_asks_for_a_script(self) -> None:
        # An unattended session runs no interpreter or JSON tool of its own: what a skill would
        # script is a command of its pack's (mason's docs/security.md).
        script = re.compile(r'python3? -c|\bjq\b|with a script|\bnode -e\b')
        for path in SKILLS:
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                with self.subTest(skill=path.parent.name, line=number):
                    self.assertIsNone(script.search(line), line)

    def test_every_mason_command_a_skill_runs_exists(self) -> None:
        usage = mason('--help').stdout
        commands = set(re.search(r'\{([^}]*)\}', usage).group(1).split(','))  # type: ignore[union-attr]
        for path in SKILLS:
            text = path.read_text(encoding='utf-8')
            for name in set(re.findall(r'`mason ([a-z][a-z-]+)', text)):
                with self.subTest(skill=path.parent.name, command=name):
                    self.assertIn(name, commands)

    def test_a_workflow_a_skill_runs_is_installed_beside_it(self) -> None:
        # As for a skill it refers to: its own pack's, or mason's.
        for path in SKILLS:
            pack = path.parent.parent
            text = ' '.join(path.read_text(encoding='utf-8').split())
            for name in set(re.findall(r'\bmason run ([a-z][a-z-]+)', text)):
                with self.subTest(skill=path.parent.name, runs=name):
                    self.assertTrue(name == 'skill-changes' or (pack / name).is_dir())

    def test_no_skill_puts_a_token_in_its_session(self) -> None:
        # Each pack fetches its own secrets in its code (mason's docs/packs.md §9.3).
        for path in SKILLS:
            with self.subTest(skill=path.parent.name):
                self.assertNotIn('mason-env:', path.read_text(encoding='utf-8'))


class SchemaPageTests(unittest.TestCase):
    def test_every_schema_has_a_page_whose_examples_validate(self) -> None:
        # A page is what `mason schema` prints: its examples can't drift from the validator.
        for name, pack in declared().items():
            for schema in pack.schemas:
                with self.subTest(pack=name, schema=schema):
                    assert pack.schema_pages is not None
                    page = pack.schema_pages / f'{schema.split("/")[0]}.md'
                    self.assertTrue(page.is_file())
                    examples: list[dict[str, Any]] = [
                        json.loads(body)
                        for body in JSON_BLOCK.findall(page.read_text(encoding='utf-8'))
                    ]
                    found = [e for e in examples if e.get('schema') == schema]
                    self.assertTrue(found)
                    for example in found:
                        self.assertEqual(validate(example), [])

    def test_mason_prints_each_page(self) -> None:
        for name, pack in declared().items():
            for schema in pack.schemas:
                with self.subTest(pack=name, schema=schema):
                    printed = mason('schema', schema)
                    self.assertEqual(printed.returncode, 0, printed.stderr)
                    self.assertTrue(printed.stdout.startswith(f'# `{schema.split("/")[0]}'))


if __name__ == '__main__':
    unittest.main()
