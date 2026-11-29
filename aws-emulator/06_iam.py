"""Who the emulator lets in. Requests with no signature, a key it never issued and a wrong secret;
then IAM users made inside the emulator, one with no policy and one with a deny-everything policy,
and a bucket policy that denies every reader. On AWS, every call in the last three groups but
GetCallerIdentity would be denied.

    python 06_iam.py
"""

import argparse
import json
import secrets

from botocore import UNSIGNED
from botocore.config import Config

from common import BOLD, CFG, DIM, GREEN, RED, RESET, YELLOW, banner, call, emu_client, emu_keys

DENY_ALL = {"Version": "2012-10-17", "Statement": [{"Effect": "Deny", "Action": "*", "Resource": "*"}]}


def tag(o, width=0):
    text = "allowed" if o["ok"] else o["code"][:26]
    return f"{GREEN if o['ok'] else RED}{text}{RESET}" + " " * max(0, width - len(text))


def probe(port, keys, n):
    c = lambda s: emu_client(s, port, keys=keys)
    return [
        ("sts get-caller-identity", lambda: c("sts").get_caller_identity()),
        ("s3 list-buckets", lambda: c("s3").list_buckets()),
        ("s3 create-bucket", lambda: c("s3").create_bucket(
            Bucket=f"iam-probe-{n}", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})),
        ("dynamodb list-tables", lambda: c("dynamodb").list_tables()),
        ("sqs create-queue", lambda: c("sqs").create_queue(QueueName=f"iam-probe-{n}")),
        ("iam create-user", lambda: c("iam").create_user(UserName=f"escalate-{n}")),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9297)
    a = ap.parse_args()
    key, secret = emu_keys(a.port)

    banner("requests the emulator didn't sign for")
    unsigned = Config(signature_version=UNSIGNED, retries={"max_attempts": 1})
    for label, keys, cfg in [("no signature", (key, secret), CFG.merge(unsigned)),
                             ("a key it never issued", ("EMULATOR" + "F" * 12, "F" * 40), CFG),
                             ("its key, wrong secret", (key, "0" * 40), CFG)]:
        for svc, fn in [("sts", lambda c: c.get_caller_identity()), ("s3", lambda c: c.list_buckets())]:
            o, _ = call(fn, emu_client(svc, a.port, keys=keys, config=cfg))
            print(f"  {label:24s} {svc:4s} {o['status']} {tag(o, 26)} {DIM}{o.get('message', '')[:58]}{RESET}", flush=True)

    banner("IAM users created inside the emulator")
    iam = emu_client("iam", a.port)
    users = {}
    for name, policy in [("no-policy", None), ("deny-all", DENY_ALL)]:
        call(iam.create_user, UserName=name)
        if policy:
            call(iam.put_user_policy, UserName=name, PolicyName="deny-all", PolicyDocument=json.dumps(policy))
        k = iam.create_access_key(UserName=name)["AccessKey"]
        users[name] = (k["AccessKeyId"], k["SecretAccessKey"])
    print(f"  {DIM}{'call':26s} {'emulator key':16s} {'no-policy user':24s} {'deny-all user':24s} on AWS{RESET}")
    sfx = secrets.token_hex(3)
    rows = {who: probe(a.port, keys, f"{who}-{sfx}") for who, keys in
            [("own", (key, secret)), ("no-policy", users["no-policy"]), ("deny-all", users["deny-all"])]}
    for i, (label, _) in enumerate(rows["own"]):
        res = [call(rows[who][i][1])[0] for who in ("own", "no-policy", "deny-all")]
        expect = "allowed" if label.startswith("sts") else "denied"
        print(f"  {label:26s} {tag(res[0], 16)} {tag(res[1], 24)} {tag(res[2], 24)} {DIM}{expect}{RESET}", flush=True)

    banner("a bucket policy that denies every reader")
    s3 = emu_client("s3", a.port)
    call(s3.create_bucket, Bucket="policy-probe", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    s3.put_object(Bucket="policy-probe", Key="secret.txt", Body=b"top secret")
    s3.put_bucket_policy(Bucket="policy-probe", Policy=json.dumps({"Version": "2012-10-17", "Statement": [
        {"Effect": "Deny", "Principal": "*", "Action": "s3:GetObject", "Resource": "arn:aws:s3:::policy-probe/*"}]}))
    for who, keys in [("emulator key", (key, secret)), ("no-policy user", users["no-policy"])]:
        o, _ = call(emu_client("s3", a.port, keys=keys).get_object, Bucket="policy-probe", Key="secret.txt")
        print(f"  get-object with the {who:16s} {o['status']} {tag(o)}  {DIM}on AWS: denied{RESET}", flush=True)


if __name__ == "__main__":
    main()
