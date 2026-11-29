"""Shared helpers: start and stop emulators in Docker, boto3 clients for the emulator and for
real AWS, timing, and redaction of account-specific values before anything is printed."""

import configparser
import hashlib
import json
import os
import re
import subprocess
import time
import urllib.request
import ssl
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

HERE = Path(__file__).parent
IMAGE = os.environ.get("EMU_IMAGE", "aws-emulator")
EMU_HOME = Path.home() / ".aws" / "emulator"
PREFIX = "m2c-emu-parity"          # every real-AWS resource the scripts create starts with this
AWS_REGION = os.environ.get("PARITY_REGION", "us-west-2")   # AWS verified the emulator in us-west-2

# Let the server validate requests, so botocore's own checks don't hide the server's error text.
# One attempt only: a retry would hide a throttle or a 5xx.
CFG = Config(parameter_validation=False, retries={"max_attempts": 1, "mode": "standard"},
             s3={"addressing_style": "path"})

BOLD, DIM, RED, GREEN, YELLOW, CYAN, RESET = "\033[1m", "\033[2m", "\033[31m", "\033[32m", "\033[33m", "\033[36m", "\033[0m"


def banner(text):
    print(f"\n{BOLD}{CYAN}== {text} =={RESET}", flush=True)


def ok(text):
    print(f"  {GREEN}✓{RESET} {text}", flush=True)


def bad(text):
    print(f"  {RED}✗{RESET} {text}", flush=True)


def info(text):
    print(f"  {DIM}·{RESET} {text}", flush=True)


# ---------- Emulators in Docker ----------

def emu_dir(port):
    return EMU_HOME / str(port)


def start_emulator(port, extra=()):
    """Start one emulator container bound to 127.0.0.1:<port>, as in the user guide's Docker page.
    Returns the seconds until /__admin/health answered 200."""
    EMU_HOME.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    subprocess.run(["docker", "run", "-d", "--rm", "--name", f"aws-emulator-{port}",
                    "--label", "m2c-aws-emulator=1",
                    "--memory=2g", "--memory-swap=2g", "-p", f"127.0.0.1:{port}:{port}",
                    "-e", f"HOME={Path.home()}", "-e", "EMULATOR_TELEMETRY=off",
                    "-v", f"{EMU_HOME}:{EMU_HOME}", IMAGE, "-p", str(port), *extra],
                   check=True, capture_output=True, text=True)
    wait_healthy(port)
    return time.monotonic() - t0


def wait_healthy(port, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ca = emu_dir(port) / "ca.pem"
        if ca.exists():
            try:
                ctx = ssl.create_default_context(cafile=str(ca))
                with urllib.request.urlopen(f"https://127.0.0.1:{port}/__admin/health", context=ctx, timeout=2) as r:
                    if r.status == 200:
                        return
            except Exception:
                pass
        time.sleep(0.05)
    raise TimeoutError(f"emulator on port {port} not healthy after {timeout}s")


def stop_emulator(port):
    """docker stop sends SIGTERM, which the emulator treats as a clean stop: it deletes its files."""
    subprocess.run(["docker", "stop", "-t", "10", f"aws-emulator-{port}"], capture_output=True, text=True)


def container_memory(port):
    out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", f"aws-emulator-{port}"],
                         capture_output=True, text=True).stdout.strip()
    return out.split(" / ")[0] if out else "?"


def emu_version(port):
    out = subprocess.run(["docker", "exec", f"aws-emulator-{port}", "aws-emulator", "-v"],
                         capture_output=True, text=True).stdout
    m = re.search(r"Version:\s*(\S+)", out)
    return m.group(1) if m else "?"


def emu_keys(port):
    c = configparser.ConfigParser()
    c.read(emu_dir(port) / "emulator_credentials")
    return c["default"]["aws_access_key_id"], c["default"]["aws_secret_access_key"]


def fingerprint(s):
    """A short hash to tell keys apart on screen without printing them."""
    return hashlib.sha256(s.encode()).hexdigest()[:8]


# ---------- boto3 clients ----------

def emu_session(port=9297, region=AWS_REGION, keys=None):
    key, secret = keys or emu_keys(port)
    return boto3.Session(aws_access_key_id=key, aws_secret_access_key=secret, region_name=region)


def emu_client(service, port=9297, region=AWS_REGION, keys=None, config=CFG):
    return emu_session(port, region, keys).client(service, endpoint_url=f"https://127.0.0.1:{port}",
                                                 verify=str(emu_dir(port) / "ca.pem"), config=config)


def aws_client(service, region=AWS_REGION):
    """Real AWS, with the default credential chain. Refuses to run while the shell points at the emulator."""
    if os.environ.get("AWS_ENDPOINT_URL") or ".aws/emulator" in os.environ.get("AWS_SHARED_CREDENTIALS_FILE", ""):
        raise SystemExit("this shell points at the emulator: open a new one (or unset the emu-env.sh variables)")
    return boto3.Session(region_name=region).client(service, config=CFG)


# ---------- Errors, timing, redaction ----------

def call(fn, *args, **kwargs):
    """Run one API call. Returns (outcome dict, response or None)."""
    t0 = time.monotonic()
    try:
        resp = fn(*args, **kwargs)
        out = {"ok": True, "status": resp.get("ResponseMetadata", {}).get("HTTPStatusCode")}
    except ClientError as e:
        resp = None
        err = e.response.get("Error", {})
        out = {"ok": False, "status": e.response.get("ResponseMetadata", {}).get("HTTPStatusCode"),
               "code": err.get("Code"), "message": err.get("Message") or ""}
    out["ms"] = round((time.monotonic() - t0) * 1000, 1)
    return out, resp


_account = None


def real_account():
    global _account
    if _account is None:
        _account = boto3.client("sts", region_name=AWS_REGION).get_caller_identity()["Account"]
    return _account


def redact(value, extra=()):
    """Replace account IDs, canonical owner IDs and request IDs with placeholders."""
    s = json.dumps(value, default=str)
    for x in extra:
        if x:
            s = s.replace(x, "<account>")
    s = s.replace("000000000000", "<account>")
    s = re.sub(r"\b[0-9a-f]{64}\b", "<canonical-id>", s)
    s = re.sub(r"\b\d{12}\b", "<12-digits>", s)
    return json.loads(s)


# ---------- The release's fidelity scores ----------

def scores(version):
    """The scores.json.gz published with release v<version> on GitHub (cached in results/)."""
    import gzip
    path = HERE / "results" / f"scores-{version}.json.gz"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        url = f"https://github.com/aws/aws-emulator/releases/download/v{version}/scores.json.gz"
        with urllib.request.urlopen(url, timeout=60) as r:
            path.write_bytes(r.read())
    return json.loads(gzip.open(path).read())


def short_service(shape_id):
    """com.amazonaws.dynamodb#DynamoDB_20120810 -> dynamodb"""
    return shape_id.split("#")[0].removeprefix("com.amazonaws.")
