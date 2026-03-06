import sys
from pathlib import Path

repo_root = Path(__file__).parent.parent
# convo_backend.* imports (e.g. from convo_backend.analyze...)
sys.path.insert(0, str(repo_root / "src"))
# bare analyze.* / collect.* / storage.* imports used in existing test files
sys.path.insert(0, str(repo_root / "src" / "convo_backend"))
