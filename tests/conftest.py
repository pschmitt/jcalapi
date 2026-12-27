import os
import tempfile

# jcalapi.app opens its cache on import
os.environ["XDG_CACHE_HOME"] = tempfile.mkdtemp(prefix="jcalapi-tests-")
for name in ("GOOGLE_CREDENTIALS", "GOOGLE_CLIENT_FILE", "GOOGLE_TOKEN_FILE"):
    os.environ.pop(name, None)
