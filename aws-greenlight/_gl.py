"""Shared helpers: run an AWS Greenlight plugin action and mask account ids.

GREENLIGHT_WORKSPACE is the folder you created the refund sample in (it holds refundbox/).
GREENLIGHT_SKILL is the plugin's skill folder; the default is where install.sh puts it.
"""
import json, os, re, subprocess, sys

SKILL = os.path.expanduser(os.environ.get(
    "GREENLIGHT_SKILL",
    "~/aws-greenlight-for-agents/plugins/greenlight-for-agents/skills/agent-policies"))
WS = os.environ.get("GREENLIGHT_WORKSPACE")
if not WS:
    sys.exit("set GREENLIGHT_WORKSPACE to the folder that holds refundbox/")
WS = os.path.abspath(os.path.expanduser(WS))
PD = os.path.join(WS, "refundbox")
# keep the plugin's local pages closed: these scripts only print
ENV = dict(os.environ, POLICY_BUILDER_NO_BROWSER="1")


def mask(s):
    """Hide 12-digit AWS account ids in anything printed."""
    return re.sub(r"\b\d{12}\b", "<account>", s)


def run(*args, stdin=None):
    """Run `sh scripts/run <action> ...` in the skill folder and return its JSON."""
    p = subprocess.run(["sh", "scripts/run", *args], cwd=SKILL, env=ENV, input=stdin,
                       capture_output=True, text=True)
    out = p.stdout.strip() or (p.stderr.strip().splitlines() or ["{}"])[-1]
    d = json.loads(out)
    if "error" in d:
        sys.exit(mask(f"{args[0]} {args[1]}: {d['error']} ({d.get('reason')})"))
    return d
