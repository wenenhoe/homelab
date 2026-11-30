"""python3 -m deliver_series.stop

The `Stop` hook of a cloud session: the end of a reply is blocked once, with a reason, when the session holds commits that no series was
delivered for. It reads the hook's JSON from standard input and prints the decision, if any. It never blocks a turn that a stop hook already
continued, and it allows the stop whenever it cannot tell, since a hook that traps a session is worse than one that stays quiet.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from deliver_series.marker import owed, reason


def decide(payload: str, repo: Path) -> dict[str, str] | None:
    """The decision to print, or None to let the session stop."""
    try:
        event = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if not isinstance(event, dict) or event.get("stop_hook_active"):
        return None
    count = owed(repo)
    return {"decision": "block", "reason": reason(count)} if count else None


def main(argv: Sequence[str] | None = None, stdin: TextIO | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    repo = Path(args[0]) if args else Path()
    decision = decide((stdin or sys.stdin).read(), repo)
    if decision:
        print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
