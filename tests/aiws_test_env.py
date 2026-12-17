"""Every test module imports this before anything from aiws.

aiws.paths and the modules built on it (retro, theme, settings, ...) read the XDG folders once,
at their first import. In a full `unittest discover` run that first import happens in whichever
test module loads first, so one module that imports aiws without redirecting them sends every
later test to the real desktop: test_retro then deleted and rewrote the real Retro state
(~/.local/state/aiws/retro: "active", profiles.json) and the Retro picture sliders stopped
reaching KWin. One temporary root for the whole run keeps every test off the real files.
"""
import atexit
import os
import shutil
import tempfile

ROOT = tempfile.mkdtemp(prefix="aiws-tests-")
for _v in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[_v] = os.path.join(ROOT, _v.lower())
atexit.register(shutil.rmtree, ROOT, True)
