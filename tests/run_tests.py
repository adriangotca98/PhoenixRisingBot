import os
import sys
import unittest
from pathlib import Path


os.environ["PYTHON_TESTING"] = "1"
os.environ.setdefault("DISCORD_BOT_TOKEN", "test-token")

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))
tests = unittest.defaultTestLoader.discover(str(project_root / "tests"))
runner = unittest.TextTestRunner(verbosity=2)
result = runner.run(tests)
raise SystemExit(0 if result.wasSuccessful() else 1)
