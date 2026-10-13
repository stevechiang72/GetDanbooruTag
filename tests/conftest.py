import atexit
import os
import shutil
import tempfile

# Set at import time: pytest imports this before any test module, and a test that builds the default app
# would otherwise open the real %LOCALAPPDATA%\DanbooruTagExplorer database.
_isolated_data_dir = tempfile.mkdtemp(prefix="dte-test-")
os.environ["LOCALAPPDATA"] = _isolated_data_dir
atexit.register(shutil.rmtree, _isolated_data_dir, ignore_errors=True)
