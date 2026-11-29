"""What happens when you call something the emulator doesn't do yet. Calls whole operations and
single features that the release's fidelity scores list as NotImplemented, plus a service the
emulator doesn't know, and prints the HTTP status and error code of each.

    python 05_not_implemented.py
"""

import argparse
import json

from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials
import urllib3

from common import (BOLD, DIM, GREEN, RESET, YELLOW, banner, call, emu_client, emu_dir, emu_keys,
                    emu_version, scores, short_service)


def probes(port):
    c = lambda s: emu_client(s, port, region="us-east-1")
    yield "bedrock-agentcore-control", "ListCodeInterpreters", "whole operation", \
        lambda: c("bedrock-agentcore-control").list_code_interpreters()
    yield "backup", "DescribeGlobalSettings", "whole operation", lambda: c("backup").describe_global_settings()
    yield "comprehend", "DetectKeyPhrases", "whole operation", \
        lambda: c("comprehend").detect_key_phrases(Text="The emulator runs on my laptop.", LanguageCode="en")
    yield "rds", "DescribeSourceRegions", "whole operation", lambda: c("rds").describe_source_regions()
    yield "memorydb", "DescribeServiceUpdates", "whole operation", lambda: c("memorydb").describe_service_updates()

    s3 = c("s3")
    s3.create_bucket(Bucket="probe-501")
    s3.put_object(Bucket="probe-501", Key="a.txt", Body=b"a")
    yield "s3", "ListObjectsV2", "plain", lambda: s3.list_objects_v2(Bucket="probe-501")
    yield "s3", "ListObjectsV2", "with OptionalObjectAttributes", \
        lambda: s3.list_objects_v2(Bucket="probe-501", OptionalObjectAttributes=["RestoreStatus"])

    kms = c("kms")
    rsa = kms.create_key(KeySpec="RSA_2048", KeyUsage="SIGN_VERIFY")["KeyMetadata"]["KeyId"]
    yield "kms", "Sign", "RSA_2048 key", lambda: kms.sign(KeyId=rsa, Message=b"hi", MessageType="RAW",
                                                          SigningAlgorithm="RSASSA_PSS_SHA_256")
    mldsa = kms.create_key(KeySpec="ML_DSA_44", KeyUsage="SIGN_VERIFY")["KeyMetadata"]["KeyId"]
    yield "kms", "Sign", "ML_DSA_44 key", lambda: kms.sign(KeyId=mldsa, Message=b"hi", MessageType="RAW",
                                                           SigningAlgorithm="ML_DSA_SHAKE_256")

    ddb = c("dynamodb")
    ddb.create_table(TableName="probe-export", BillingMode="PAY_PER_REQUEST",
                     KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
                     AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}])
    ddb.get_waiter("table_exists").wait(TableName="probe-export", WaiterConfig={"Delay": 1})
    ddb.update_continuous_backups(TableName="probe-export",
                                  PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True})
    arn = ddb.describe_table(TableName="probe-export")["Table"]["TableArn"]
    for fmt in ("DYNAMODB_JSON", "ION"):
        yield "dynamodb", "ExportTableToPointInTime", f"ExportFormat {fmt}", \
            lambda fmt=fmt: ddb.export_table_to_point_in_time(TableArn=arn, S3Bucket="probe-501", ExportFormat=fmt)

    def unknown():
        key, secret = emu_keys(port)
        req = AWSRequest("POST", f"https://127.0.0.1:{port}/", data=b"{}",
                         headers={"X-Amz-Target": "NoSuchService.DoThing", "Content-Type": "application/x-amz-json-1.1"})
        SigV4Auth(Credentials(key, secret), "nosuchservice", "us-east-1").add_auth(req)
        r = urllib3.PoolManager(ca_certs=str(emu_dir(port) / "ca.pem")).request(
            "POST", req.url, body=req.body, headers=dict(req.headers))
        body = json.loads(r.data or b"{}")
        from botocore.exceptions import ClientError
        raise ClientError({"Error": {"Code": body.get("__type", body.get("code", "?")).split("#")[-1],
                                     "Message": body.get("message", body.get("Message", ""))},
                           "ResponseMetadata": {"HTTPStatusCode": r.status}}, "Unknown")
    yield "nosuchservice", "DoThing", "a service with no model", unknown


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9297)
    a = ap.parse_args()
    ver = emu_version(a.port)
    flagged = {}
    for u in scores(ver)["units"]:
        d = u.get("detail", {})
        if d.get("actual", {}).get("errorCode") == "NotImplemented":
            for s in u["services"]:
                flagged.setdefault(short_service(s), set()).add(d.get("operation"))
    banner(f"calls the emulator v{ver} may not implement")
    for svc, op, what, fn in probes(a.port):
        o, _ = call(fn)
        tag = f"{svc} {op}"
        listed = op in flagged.get(svc.replace("-", ""), ())
        note = f"{DIM}(a 501 in the scores too){RESET}" if listed and not o["ok"] else ""
        if o["ok"]:
            print(f"  {GREEN}{o['status']}{RESET} {tag:45s} {what:32s} ok", flush=True)
        else:
            print(f"  {YELLOW}{o['status']}{RESET} {tag:45s} {what:32s} {o['code']} {note}", flush=True)
            if o["status"] in (404, 501):
                m = o["message"]
                print(f"      {DIM}{m if len(m) <= 116 else m[:115] + '…'}{RESET}")


if __name__ == "__main__":
    main()
