"""What a running emulator gives you: the files it writes, who you are on it, its health route,
and the fidelity scores AWS published with this exact release.

    python 02_how_it_works.py
"""

import argparse
import collections
import configparser
import json
import ssl
import stat
import subprocess
import urllib.request

from common import (BOLD, DIM, RESET, banner, emu_client, emu_dir, emu_keys, emu_version, info, ok,
                    scores, short_service)

SHOW = {"s3": "S3", "dynamodb": "DynamoDB", "sqs": "SQS", "sts": "STS", "kms": "KMS", "lambda": "Lambda",
        "iam": "IAM", "ec2": "EC2", "cloudformation": "CloudFormation"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9297)
    a = ap.parse_args()
    d = emu_dir(a.port)

    banner(f"~/.aws/emulator/{a.port}/")
    for p in sorted(d.iterdir()):
        info(f"{p.name:22s} {p.stat().st_size:4d} bytes  mode {stat.S_IMODE(p.stat().st_mode):o}")
    key, secret = emu_keys(a.port)
    ok(f"access key: {key[:8]}… ({len(key)} chars), secret: {len(secret)} chars, new on every start")
    cfg = configparser.ConfigParser()
    cfg.read(d / "config")
    ok(f"config: endpoint_url = {cfg['default']['endpoint_url']}, region = {cfg['default']['region']}")

    banner("who am I, and is it up?")
    me = emu_client("sts", a.port).get_caller_identity()
    ok(f"sts get-caller-identity: account {me['Account']}, {me['Arn']}")
    ctx = ssl.create_default_context(cafile=str(d / "ca.pem"))
    with urllib.request.urlopen(f"https://127.0.0.1:{a.port}/__admin/health", context=ctx) as r:
        ok(f"GET /__admin/health: {r.status} {r.read().decode().strip()}")
    logs = subprocess.run(["docker", "logs", f"aws-emulator-{a.port}"], capture_output=True, text=True)
    for line in (logs.stdout + logs.stderr).splitlines():
        if "emulator server information" in line:
            f = json.loads(line)["fields"]
            info(f"startup line keys: {', '.join(k for k in f if k != 'message')}")

    ver = emu_version(a.port)
    banner(f"fidelity scores published with v{ver}")
    sc = scores(ver)
    units = sc["units"]
    per = collections.defaultdict(lambda: [0, 0])
    for u in units:
        for s in u["services"]:
            per[short_service(s).split(".")[0]][1] += 1
            per[short_service(s).split(".")[0]][0] += u["outcome"] == "pass"
    passed = sum(u["outcome"] == "pass" for u in units)
    ok(f"{len(units):,} test units over {len(per)} services, scored {sc['scoredAt'][:16]}Z: "
       f"{BOLD}{passed:,} pass ({100 * passed / len(units):.1f}%){RESET}")
    ni = sum(u.get("detail", {}).get("actual", {}).get("errorCode") == "NotImplemented" for u in units)
    info(f"{ni} units failed on a 501 NotImplemented; the other failures got a different answer from AWS")
    for s, name in sorted(SHOW.items(), key=lambda kv: -per[kv[0]][0] / max(per[kv[0]][1], 1)):
        p, n = per[s]
        bar = "█" * round(20 * p / n)
        print(f"    {name:15s} {p:5,}/{n:<5,} {100 * p / n:5.1f}%  {DIM}{bar}{RESET}")
    print(f"  {DIM}a unit that touches several services counts once for each{RESET}")


if __name__ == "__main__":
    main()
