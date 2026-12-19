import os
os.environ.setdefault("SA_ENABLE_AI", "0")  # tests never call the real API
import os
import tempfile

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_db.name}"
