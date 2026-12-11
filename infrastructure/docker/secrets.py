"""Generate volume-local credentials once, including after interrupted initialization."""

import os
import secrets
from pathlib import Path

for name in ("axi_owner", "axi_app", "redis_password"):
    root = Path("/run/axi") / name
    target = root / "value"
    if not target.exists():
        temp = root / "pending"
        temp.write_text(secrets.token_hex(32))
        os.chmod(temp, 0o444)
        temp.replace(target)
