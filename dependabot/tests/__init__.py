import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

# The pack's directory: its skills and schema pages are beside its tests.
ROOT = Path(__file__).resolve().parent.parent
# The `mason` command of the environment the tests run in: mason, with this workspace's packs.
MASON = str(Path(sys.executable).parent / 'mason')

# mason keeps settings, run state, clones and skills in the developer's home directory
# (mason's paths.py). Tests must never read or write the real ones, so every XDG base directory mason uses
# points into one temporary directory for the whole run, subprocesses included. A new directory
# in paths.py needs its variable here.
HOME = Path(tempfile.mkdtemp(prefix='mason-tests-'))
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
for variable, sub in (
    ('XDG_CONFIG_HOME', 'config'),
    ('XDG_STATE_HOME', 'state'),
    ('XDG_CACHE_HOME', 'cache'),
    ('XDG_DATA_HOME', 'data'),
):
    os.environ[variable] = str(HOME / sub)
# The store follows XDG_DATA_HOME unless this moves it: never the developer's own.
os.environ.pop('MASON_RESULTS_HOME', None)
# Skills installed with --global live under HOME (~/.claude/skills), so HOME is the same directory.
os.environ['HOME'] = str(HOME)
# The workflows are whatever workflow skills are installed; in the tests, this pack's.
os.environ['MASON_SKILLS_PATH'] = str(ROOT / 'skills')


def settings_file(project: str) -> Path:
    """A project's settings file, where mason reads it: `~/.config/mason/projects/<group>/<name>.toml`
    (mason's README), under the tests' configuration directory."""
    group, name = project.split('/')
    return HOME / 'config' / 'mason' / 'projects' / group / f'{name}.toml'


def mason(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run the `mason` command, as a skill does."""
    return subprocess.run([MASON, *args], capture_output=True, text=True, cwd=cwd, check=False)


def render_change(
    change: dict[str, Any],
    findings: Sequence[dict[str, Any]],
    run: dict[str, Any],
    others: Sequence[dict[str, Any]] = (),
) -> str:
    """A change's pull request body, as `mason render-change` makes it with the pack's parts."""
    with tempfile.TemporaryDirectory() as tmp:
        files = {}
        for name, content in (
            ('change.json', change),
            ('run.json', run),
            ('findings.json', list(findings)),
            ('others.json', list(others)),
        ):
            files[name] = Path(tmp) / name
            files[name].write_text(json.dumps(content), encoding='utf-8')
        args = [str(files['change.json']), '--run', str(files['run.json'])]
        args += ['--findings', str(files['findings.json'])]
        if others:
            args += ['--not-in-this-pr', str(files['others.json'])]
        result = mason('render-change', *args)
    if result.returncode != 0:
        raise AssertionError(f'mason render-change failed: {result.stderr}')
    return result.stdout
