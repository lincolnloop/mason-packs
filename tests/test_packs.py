"""What holds for every pack here: its code uses only mason's API, its skills follow mason's
rules for workflow skills, and it is declared where mason finds it."""

import ast
import json
import re
import tomllib
import unittest
from pathlib import Path

from artifacts import packs, project, skills, validate, version

ROOT = Path(__file__).resolve().parent.parent
PACKS = sorted(p.parent for p in ROOT.glob('*/pyproject.toml'))
SKILLS = sorted(ROOT.glob('*/skills/*/SKILL.md'))
JSON_BLOCK = re.compile(r'^```json\n(.*?)^```$', re.DOTALL | re.MULTILINE)


class CodeTests(unittest.TestCase):
    def test_a_pack_uses_only_the_api(self) -> None:
        for path in sorted(ROOT.glob('*/src/mason_*/*.py')):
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
                        own = path.parent.name
                        if name.startswith('mason_'):
                            self.assertEqual(name.split('.')[0], own)

    def test_each_pack_is_declared_and_loads(self) -> None:
        loaded = {pack.name: pack for pack in packs.installed().packs}
        self.assertEqual(packs.installed().problems, ())
        for directory in PACKS:
            with self.subTest(pack=directory.name):
                config = tomllib.loads((directory / 'pyproject.toml').read_text())
                self.assertEqual(config['project']['dependencies'], [])  # never mason itself
                (name,) = config['project']['entry-points']['mason.packs']
                self.assertEqual(name, directory.name)
                shipped = sorted(p.name for p in (directory / 'skills').iterdir())
                self.assertEqual(sorted(loaded[name].skills), shipped)
                self.assertEqual(loaded[name].requires, _requires(directory))


class SchemaPageTests(unittest.TestCase):
    def test_every_schema_has_a_page_whose_examples_validate(self) -> None:
        # A page is what `mason schema` prints: its examples can't drift from the validator.
        for pack in packs.installed().packs:
            if pack.name not in {d.name for d in PACKS}:
                continue
            for schema in pack.schemas:
                with self.subTest(pack=pack.name, schema=schema):
                    assert pack.schema_pages is not None
                    page = pack.schema_pages / f'{schema.split("/")[0]}.md'
                    self.assertTrue(page.is_file())
                    examples = [
                        json.loads(body)
                        for body in JSON_BLOCK.findall(page.read_text(encoding='utf-8'))
                    ]
                    found = [e for e in examples if e.get('schema') == schema]
                    self.assertTrue(found)
                    for example in found:
                        self.assertEqual(validate(example), [])


def _requires(directory: Path) -> str:
    """The mason versions every skill of a pack states: the pack states the same."""
    found = {skills.read(p).requires for p in (directory / 'skills').glob('*/SKILL.md')}
    assert len(found) == 1, found
    return found.pop()


class SkillTests(unittest.TestCase):
    def test_every_skill_states_a_range_this_mason_meets(self) -> None:
        engine = version.package_version()
        for path in SKILLS:
            with self.subTest(skill=path.parent.name):
                skill = skills.read(path)
                self.assertEqual(skill.name, path.parent.name)
                self.assertIsNotNone(skill.version)
                self.assertIsNone(skill.problem(engine))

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

    def test_gh_takes_the_repository_and_mason_the_project(self) -> None:
        for path in SKILLS:
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                with self.subTest(skill=path.parent.name, line=number):
                    if re.search(r'\bgh (issue|pr|api|label|repo)\b', line):
                        self.assertNotIn('--project', line)
                    if re.search(r'\bmason (publish|results|note)\b', line):
                        self.assertNotIn('--repo', line)

    def test_each_packs_example_settings_are_its_workflows_and_valid(self) -> None:
        for path in sorted(ROOT.glob('*/settings.example.toml')):
            pack = path.parent
            config = tomllib.loads(path.read_text(encoding='utf-8'))
            sections = {
                p.parent.name: skills.parse_settings(p.read_text())
                for p in (pack / 'skills').glob('*/settings.toml')
            }
            with self.subTest(pack=pack.name):
                self.assertLessEqual(set(config), set(sections))
                self.assertEqual(project.check(config, (), sections), [])

    def test_every_skill_declares_readable_settings(self) -> None:
        for path in sorted(ROOT.glob('*/skills/*/settings.toml')):
            with self.subTest(skill=path.parent.name):
                settings = skills.parse_settings(path.read_text())
                self.assertTrue(settings.keys)
                for setting in settings.keys.values():
                    if setting.detect:
                        self.assertIn(setting.detect, project.DETECTORS)


if __name__ == '__main__':
    unittest.main()
