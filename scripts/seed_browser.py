"""Print ephemeral browser credentials to the CI launcher's private pipe."""

import json
import os
from uuid import uuid4

from scripts.release_probe import Probe


def main() -> None:
    probe = Probe(os.environ["AXI_SMOKE_BASE"], "Browser " + uuid4().hex[:12])
    probe.seed_browser()
    print(json.dumps(probe.accounts))


if __name__ == "__main__":
    main()
