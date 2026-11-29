"""Compare results/emu.json with results/aws.json, step by step.

    python 04_diff.py
"""

import json
import re
from pathlib import Path

from common import BOLD, DIM, GREEN, RED, RESET, YELLOW, banner

R = Path(__file__).parent / "results"


def endpoint_free(v):
    """Views with the endpoint's host removed: a queue URL or a bucket Location differs only by it."""
    s = re.sub(r"https?://([^./\"]+)\.s3[.-][^/\"]*amazonaws\.com/", r"<endpoint>/\1/", json.dumps(v))
    return json.loads(re.sub(r"https?://[^/\"]+/", "<endpoint>/", s))


def show(tag, r):
    if r["ok"]:
        txt = f"{r['status']} ok"
        if r.get("view"):
            txt += f"  {json.dumps(r['view'])[:110]}"
    else:
        txt = f"{r['status']} {r['code']}: {r['message'][:110]}"
    print(f"        {DIM}{tag}:{RESET} {txt}")


def main():
    emu, aws = (json.loads((R / f"{t}.json").read_text()) for t in ("emu", "aws"))
    banner(f"emulator vs AWS: {len(emu['rows'])} steps")
    counts = {"same": 0, "message": 0, "endpoint": 0, "differs": 0}
    for e, a in zip(emu["rows"], aws["rows"]):
        assert e["step"] == a["step"], (e["step"], a["step"])
        label = f"{e['service']:9s} {e['step']:40s}"
        if (e["ok"], e["status"], e.get("code")) != (a["ok"], a["status"], a.get("code")):
            kind = "differs"
        elif not e["ok"] and e["message"] != a["message"]:
            kind = "message"
        elif e.get("view") != a.get("view"):
            kind = "endpoint" if endpoint_free(e.get("view")) == endpoint_free(a.get("view")) else "differs"
        else:
            kind = "same"
        counts[kind] += 1
        if kind == "same":
            what = e.get("code") or "ok"
            print(f"  {GREEN}same    {RESET} {label} {DIM}{what}{RESET}", flush=True)
        else:
            color = {"message": YELLOW, "endpoint": DIM, "differs": RED}[kind]
            name = {"message": "message ", "endpoint": "endpoint", "differs": "DIFFERS "}[kind]
            print(f"  {color}{name}{RESET} {label}", flush=True)
            show("emu", e)
            show("aws", a)
    n = len(emu["rows"])
    print(f"\n  {BOLD}{counts['same']}/{n} identical{RESET}, {counts['endpoint']} differ only by the endpoint URL, "
          f"{counts['message']} same error code with other text, "
          f"{BOLD}{counts['differs']} different result{'s' if counts['differs'] != 1 else ''}{RESET}")
    print(f"  emulator {emu['seconds']} s, AWS {aws['seconds']} s for the same {n} calls")


if __name__ == "__main__":
    main()
