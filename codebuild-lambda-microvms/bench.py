"""Benchmark CodeBuild on Lambda MicroVM compute against on-demand EC2 (and Lambda) compute.

  python bench.py setup                                  # role + one project per workload and config
  python bench.py setup --workloads app                  # only the real-app projects
  python bench.py run quick --runs 10                    # 10 sequential builds per config, configs in parallel
  python bench.py run compile --runs 10 --configs mvm-1 mvm-2
  python bench.py burst quick --config mvm-2 --builds 10 # N builds started at once
  python bench.py report                                 # tables from results/runs.jsonl
  python cleanup.py                                      # delete everything this created

Every build is a real CodeBuild build. Times come from the build's phases (batch-get-builds);
use above the base size comes from buildspecs/sampler.py, which runs inside the build;
cost is the price list's rate times what each mode bills (pricing.py).
"""
import argparse
import json
import os
import statistics
import sys
import threading
import time
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

import pricing

HERE = Path(__file__).parent
RESULTS = HERE / "results" / "runs.jsonl"
PREFIX = "m2c-bench"
ROLE = "m2c-codebuild-bench"
TAG = {"key": "m2c-bench", "value": "codebuild-lambda-microvms"}

ARM_IMAGE = "aws/codebuild/amazonlinux-aarch64-standard:3.0"
X86_IMAGE = "aws/codebuild/amazonlinux-x86_64-standard:5.0"
MICROVM_IMAGE = "aws/codebuild/amazonlinux-aarch64-lambda-microvm-standard:python3.13"
LAMBDA_IMAGE = "aws/codebuild/amazonlinux-aarch64-lambda-standard:python3.13"
# The real app builds with Java: MicroVM images are one per runtime, the EC2 standard image has them all.
IMAGE_OVERRIDES = {("app", "microvm"): "aws/codebuild/amazonlinux-aarch64-lambda-microvm-standard:corretto21"}

# name: (mode, environment type, compute type, image, base vCPU, base GB, arch for EC2 pricing)
CONFIGS = {
    "ec2-arm-s":  ("ec2", "ARM_CONTAINER", "BUILD_GENERAL1_SMALL", ARM_IMAGE, 2, 4, "ARM"),
    "ec2-arm-m":  ("ec2", "ARM_CONTAINER", "BUILD_GENERAL1_MEDIUM", ARM_IMAGE, 4, 8, "ARM"),
    "ec2-x86-s":  ("ec2", "LINUX_CONTAINER", "BUILD_GENERAL1_SMALL", X86_IMAGE, 2, 4, "LINUX"),
    "mvm-1":      ("microvm", "ARM_LAMBDA_MICROVM", "BUILD_MICROVM_BASE_2GB", MICROVM_IMAGE, 1, 2, None),
    "mvm-2":      ("microvm", "ARM_LAMBDA_MICROVM", "BUILD_MICROVM_BASE_4GB", MICROVM_IMAGE, 2, 4, None),
    "mvm-4":      ("microvm", "ARM_LAMBDA_MICROVM", "BUILD_MICROVM_BASE_8GB", MICROVM_IMAGE, 4, 8, None),
    "lambda-4gb": ("lambda", "ARM_LAMBDA_CONTAINER", "BUILD_LAMBDA_4GB", LAMBDA_IMAGE, 0, 4, None),
}
WORKLOADS = {   # workload: (privileged, configs it runs on)
    "quick":   (False, ["ec2-arm-s", "ec2-arm-m", "ec2-x86-s", "mvm-1", "mvm-2", "mvm-4", "lambda-4gb"]),
    "docker":  (True,  ["ec2-arm-s", "ec2-arm-m", "ec2-x86-s", "mvm-1", "mvm-2", "mvm-4"]),
    "compile": (False, ["ec2-arm-s", "ec2-arm-m", "mvm-1", "mvm-2", "mvm-4"]),
    "app":     (False, ["ec2-arm-s", "ec2-arm-m", "mvm-1", "mvm-2", "mvm-4"]),
}

session = boto3.Session(region_name=os.environ.get("AWS_REGION", "us-east-1"))
# Many streams poll at once, so let botocore back off on throttling instead of failing.
RETRY = Config(retries={"max_attempts": 12, "mode": "adaptive"})
cb = session.client("codebuild", config=RETRY)
logs = session.client("logs", config=RETRY)
lock = threading.Lock()


def project_name(workload, config):
    return f"{PREFIX}-{workload}-{config}"


def render_buildspec(workload):
    """Insert sampler.py and summary.py into the workload's buildspec, at the placeholders' indent."""
    out = []
    for line in (HERE / "buildspecs" / f"{workload}.yml").read_text().splitlines():
        for key, file in (("{{SAMPLER}}", "sampler.py"), ("{{SUMMARY}}", "summary.py")):
            if key in line:
                indent = line[: len(line) - len(line.lstrip())]
                out += [indent + l if l else "" for l in (HERE / "buildspecs" / file).read_text().splitlines()]
                break
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def ensure_role():
    iam = session.client("iam")
    try:
        return iam.get_role(RoleName=ROLE)["Role"]["Arn"]
    except iam.exceptions.NoSuchEntityException:
        pass
    trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "codebuild.amazonaws.com"},
                                                     "Action": "sts:AssumeRole"}]}
    arn = iam.create_role(RoleName=ROLE, AssumeRolePolicyDocument=json.dumps(trust),
                          Tags=[{"Key": TAG["key"], "Value": TAG["value"]}])["Role"]["Arn"]
    logs_policy = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
                   "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
                   "Resource": f"arn:aws:logs:*:*:log-group:/aws/codebuild/{PREFIX}-*"}]}
    iam.put_role_policy(RoleName=ROLE, PolicyName="logs", PolicyDocument=json.dumps(logs_policy))
    time.sleep(15)   # let IAM propagate before CodeBuild checks the role
    return arn


def setup(args):
    ensure_role()
    for workload, (privileged, configs) in WORKLOADS.items():
        if args.workloads and workload not in args.workloads:
            continue
        spec = render_buildspec(workload)
        for config in configs:
            mode, env_type, compute, image, vcpu, gb, _ = CONFIGS[config]
            image = IMAGE_OVERRIDES.get((workload, mode), image)
            env = {"type": env_type, "image": image, "computeType": compute, "privilegedMode": privileged,
                   "environmentVariables": [{"name": "M2C_BASE_VCPU", "value": str(vcpu)},
                                            {"name": "M2C_BASE_GB", "value": str(gb)}]}
            kw = dict(name=project_name(workload, config), source={"type": "NO_SOURCE", "buildspec": spec},
                      artifacts={"type": "NO_ARTIFACTS"}, environment=env, serviceRole=ROLE,
                      timeoutInMinutes=30, tags=[TAG])
            if mode == "lambda":
                kw.pop("timeoutInMinutes")      # Lambda compute has no custom timeout
            for attempt in range(6):
                try:
                    try:
                        cb.create_project(**kw)
                        print("created", kw["name"])
                    except cb.exceptions.ResourceAlreadyExistsException:
                        kw.pop("tags", None)
                        cb.update_project(**kw)
                        print("updated", kw["name"])
                    break
                except ClientError as e:
                    if "service role" in str(e) and attempt < 5:
                        time.sleep(10)
                        continue
                    raise


def start(project):
    """start-build, retrying while the account's concurrency limit refuses it."""
    waited = 0.0
    while True:
        try:
            return cb.start_build(projectName=project)["build"]["id"], waited
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code in ("AccountLimitExceededException", "ThrottlingException"):
                time.sleep(5)
                waited += 5
                continue
            raise


def wait(ids):
    while True:
        builds = []
        for i in range(0, len(ids), 100):
            builds += cb.batch_get_builds(ids=ids[i:i + 100])["builds"]
        if all(b["buildStatus"] != "IN_PROGRESS" for b in builds):
            return builds
        time.sleep(5)


def log_lines(build):
    g = build.get("logs", {})
    if not g.get("groupName"):
        return []
    kw = dict(logGroupName=g["groupName"], logStreamName=g["streamName"], startFromHead=True)
    lines, token = [], None
    for _ in range(3):              # logs can land a few seconds after the build ends
        try:
            while True:
                r = logs.get_log_events(**kw, **({"nextToken": token} if token else {}))
                lines += [e["message"].rstrip() for e in r["events"]]
                if r["nextForwardToken"] == token:
                    break
                token = r["nextForwardToken"]
        except logs.exceptions.ResourceNotFoundException:
            pass
        if any(l.startswith("M2C_USAGE ") for l in lines):
            break
        time.sleep(5)
    return lines


def record(build, workload, config, test, start_wait):
    mode, _, compute, _, vcpu, gb, arch = CONFIGS[config]
    phases = {p["phaseType"]: p for p in build["phases"]}
    total = (build["endTime"] - build["startTime"]).total_seconds()
    from_prov = (build["endTime"] - phases["PROVISIONING"]["startTime"]).total_seconds() if "PROVISIONING" in phases else None
    lines = log_lines(build)
    usage = next((json.loads(l.split(" ", 1)[1]) for l in lines if l.startswith("M2C_USAGE ")), {})
    result = next((l for l in reversed(lines) if any(w in l for w in ("passed", "flask ", "built ", "BUILD SUCCESS", "BUILD FAILURE"))), "")
    if mode == "ec2":
        cost, billed = pricing.ec2_cost(total, compute, arch)
        base_cost, burst_cost = cost, 0.0
    elif mode == "lambda":
        cost, billed = pricing.lambda_cost(total, compute)
        base_cost, burst_cost = cost, 0.0
    else:
        base_cost, burst_cost, billed = pricing.microvm_cost(from_prov, vcpu, gb, usage.get("vcpu_s_above_base", 0),
                                                             usage.get("gb_s_above_base", 0))
        cost = base_cost + burst_cost
    rec = {
        "test": test, "workload": workload, "config": config, "mode": mode, "id": build["id"].split(":")[1],
        "status": build["buildStatus"], "submitted": build["startTime"].isoformat(),
        "start_retry_wait_s": start_wait,
        "queued_s": phases.get("QUEUED", {}).get("durationInSeconds"),
        "provisioning_s": phases.get("PROVISIONING", {}).get("durationInSeconds"),
        "build_phase_s": phases.get("BUILD", {}).get("durationInSeconds"),
        "to_install_s": (phases["INSTALL"]["startTime"] - build["startTime"]).total_seconds() if "INSTALL" in phases else None,
        "total_s": round(total, 2), "from_provisioning_s": round(from_prov, 2) if from_prov else None,
        "billed_s": billed, "cost_usd": round(cost, 6), "base_cost_usd": round(base_cost, 6),
        "burst_cost_usd": round(burst_cost, 6), "usage": usage, "result": result[-80:],
    }
    with lock:
        RESULTS.parent.mkdir(exist_ok=True)
        with RESULTS.open("a") as f:
            f.write(json.dumps(rec) + "\n")
    return rec


def show(r):
    u = r["usage"]
    print(f"{r['workload']:8} {r['config']:10} {r['status']:9} queued {r['queued_s']}s  provisioning {r['provisioning_s']}s  "
          f"build {r['build_phase_s']}s  total {r['total_s']:.1f}s  billed {r['billed_s']}s  ${r['cost_usd']:.5f}"
          + (f"  nproc {u.get('nproc')} peak {u.get('peak_vcpu')} vCPU" if u else ""), flush=True)


def run(args):
    configs = args.configs or WORKLOADS[args.workload][1]

    def stream(config):
        for _ in range(args.runs):
            bid, waited = start(project_name(args.workload, config))
            show(record(wait([bid])[0], args.workload, config, args.test or f"seq-{args.workload}", waited))

    threads = [threading.Thread(target=stream, args=(c,)) for c in configs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def burst(args):
    project = project_name(args.workload, args.config)
    started = dict(start(project) for _ in range(args.builds))   # build id -> seconds start-build was refused
    for b in wait(list(started)):
        show(record(b, args.workload, args.config, args.test or f"burst-{args.config}", started[b["id"]]))


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def report(args):
    rows = [json.loads(l) for l in RESULTS.read_text().splitlines()]
    groups = {}
    for r in rows:
        if r["status"] == "SUCCEEDED" and (not args.test or r["test"].startswith(args.test)):
            groups.setdefault((r["test"], r["workload"], r["config"]), []).append(r)
    print(f"{'test':16} {'config':10} {'n':>3} {'start med':>9} {'start p90':>9} {'build med':>9} {'total med':>9} "
          f"{'billed med':>10} {'cost med':>9} {'burst %':>7} {'nproc':>5} {'peak vCPU':>9}")
    for (test, workload, config), rs in sorted(groups.items()):
        start_s = [(r["queued_s"] or 0) + (r["provisioning_s"] or 0) for r in rs]
        cost = [r["cost_usd"] for r in rs]
        burst_share = sum(r["burst_cost_usd"] for r in rs) / max(1e-9, sum(cost))
        print(f"{test:16} {config:10} {len(rs):3} {statistics.median(start_s):9.1f} {pct(start_s, 0.9):9.1f} "
              f"{statistics.median(r['build_phase_s'] for r in rs):9.1f} {statistics.median(r['total_s'] for r in rs):9.1f} "
              f"{statistics.median(r['billed_s'] for r in rs):10.0f} {statistics.median(cost):9.5f} {100 * burst_share:6.1f}% "
              f"{rs[0]['usage'].get('nproc', '-'):>5} {statistics.median(r['usage'].get('peak_vcpu', 0) for r in rs):9.2f}")
    shown = [r for rs in groups.values() for r in rs]
    print(f"{len(shown)} builds, ${sum(r['cost_usd'] for r in shown):.4f} at list price")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("setup")
    st.add_argument("--workloads", nargs="*", choices=WORKLOADS, help="only these (default: all)")
    r = sub.add_parser("run")
    r.add_argument("workload", choices=WORKLOADS)
    r.add_argument("--runs", type=int, default=10)
    r.add_argument("--configs", nargs="*")
    r.add_argument("--test")
    b = sub.add_parser("burst")
    b.add_argument("workload", choices=WORKLOADS)
    b.add_argument("--config", required=True)
    b.add_argument("--builds", type=int, default=10)
    b.add_argument("--test")
    rep = sub.add_parser("report")
    rep.add_argument("--test", help="only tests whose name starts with this (seq- = the 10-run matrix)")
    a = p.parse_args()
    {"setup": setup, "run": run, "burst": burst, "report": report}[a.cmd](a)
