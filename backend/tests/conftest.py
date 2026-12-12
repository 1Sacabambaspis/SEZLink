"""Points the app at a throwaway database and storage folder, so running the tests never writes into the
demonstration data. The API tests sign in, ask questions and solve consortia, and all of that is audited."""
import os
import tempfile
from pathlib import Path

_scratch = Path(tempfile.mkdtemp(prefix="sezlink-tests-"))
os.environ["SEZLINK_DATABASE_URL"] = f"sqlite:///{_scratch / 'sezlink-test.db'}"
os.environ["SEZLINK_STORAGE_DIR"] = str(_scratch / "storage")
