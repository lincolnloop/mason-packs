"""The checks every pack is held to. mason keeps its settings, state and store in the developer's
home directory, so every XDG base directory it uses points into one temporary directory for the
whole run, subprocesses included: the tests never read or write the developer's own."""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

HOME = Path(tempfile.mkdtemp(prefix='mason-pack-checks-'))
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
for variable, sub in (
    ('XDG_CONFIG_HOME', 'config'),
    ('XDG_STATE_HOME', 'state'),
    ('XDG_CACHE_HOME', 'cache'),
    ('XDG_DATA_HOME', 'data'),
):
    os.environ[variable] = str(HOME / sub)
os.environ.pop('MASON_RESULTS_HOME', None)
os.environ['HOME'] = str(HOME)
