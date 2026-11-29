"""Run the same DynamoDB, S3 and SQS calls against the emulator and against real AWS, and save
what each returned: status, error code and message, and a few fields of each response.

    python 03_parity.py              # both targets, then: python 04_diff.py
    python 03_parity.py --only emu   # the emulator only (no AWS account needed)
"""

import argparse
import base64
import hashlib
import json
import secrets
import time
from pathlib import Path

from common import (AWS_REGION, BOLD, DIM, GREEN, PREFIX, RESET, YELLOW, aws_client, banner, call,
                    emu_client, real_account, redact)

OUT = Path(__file__).parent / "results"


def steps(c, n):
    """Yield (service, step, outcome, view). c: clients, n: resource names."""
    ddb, s3, sqs = c["dynamodb"], c["s3"], c["sqs"]
    keys = dict(KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
                AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"},
                                      {"AttributeName": "sk", "AttributeType": "S"}],
                BillingMode="PAY_PER_REQUEST")
    T = n["table"]

    # ---- DynamoDB ----
    o, _ = call(ddb.create_table, TableName="ab", **keys)
    yield "dynamodb", "create-table, 2-char name", o, None
    o, r = call(ddb.create_table, TableName=T, **keys)
    yield "dynamodb", "create-table", o, r and {"TableStatus": r["TableDescription"]["TableStatus"]}
    t0 = time.monotonic()
    while True:
        o, r = call(ddb.describe_table, TableName=T)
        if not o["ok"] or r["Table"]["TableStatus"] == "ACTIVE" or time.monotonic() - t0 > 120:
            break
        time.sleep(0.5)
    o["ms"] = round((time.monotonic() - t0) * 1000, 1)
    yield "dynamodb", "wait until ACTIVE", o, r and {"TableStatus": r["Table"]["TableStatus"]}
    item = {"pk": {"S": "order#1"}, "sk": {"S": "v1"}, "qty": {"N": "2"}, "state": {"S": "new"}}
    o, _ = call(ddb.put_item, TableName=T, Item=item)
    yield "dynamodb", "put-item", o, None
    o, r = call(ddb.get_item, TableName=T, Key={"pk": item["pk"], "sk": item["sk"]})
    yield "dynamodb", "get-item", o, r and {"Item": r.get("Item")}
    o, r = call(ddb.query, TableName=T, KeyConditionExpression="pk = :p", ExpressionAttributeValues={":p": item["pk"]})
    yield "dynamodb", "query", o, r and {"Count": r["Count"], "ScannedCount": r["ScannedCount"]}
    o, r = call(ddb.update_item, TableName=T, Key={"pk": item["pk"], "sk": item["sk"]},
                UpdateExpression="ADD qty :one SET #s = :s", ExpressionAttributeNames={"#s": "state"},
                ExpressionAttributeValues={":one": {"N": "1"}, ":s": {"S": "paid"}}, ReturnValues="ALL_NEW")
    yield "dynamodb", "update-item, ALL_NEW", o, r and {"Attributes": r.get("Attributes")}
    o, _ = call(ddb.put_item, TableName=T, Item=item, ConditionExpression="attribute_not_exists(pk)")
    yield "dynamodb", "put-item if absent", o, None
    o, _ = call(ddb.put_item, TableName=T, Item={"pk": {"S": "order#2"}, "qty": {"N": "1"}})
    yield "dynamodb", "put-item without sort key", o, None
    o, _ = call(ddb.query, TableName=T, KeyConditionExpression="qty = :q", ExpressionAttributeValues={":q": {"N": "3"}})
    yield "dynamodb", "query on a non-key attribute", o, None
    o, _ = call(ddb.update_item, TableName=T, Key={"pk": item["pk"], "sk": item["sk"]},
                UpdateExpression="ADD #s :one", ExpressionAttributeNames={"#s": "state"},
                ExpressionAttributeValues={":one": {"N": "1"}})
    yield "dynamodb", "update-item, ADD to a string", o, None
    o, r = call(ddb.transact_write_items, TransactItems=[
        {"Put": {"TableName": T, "Item": {"pk": {"S": "order#3"}, "sk": {"S": "v1"}}}},
        {"ConditionCheck": {"TableName": T, "Key": {"pk": item["pk"], "sk": item["sk"]},
                            "ConditionExpression": "#s = :new", "ExpressionAttributeNames": {"#s": "state"},
                            "ExpressionAttributeValues": {":new": {"S": "new"}}}}])
    yield "dynamodb", "transact-write, failing check", o, None
    o, _ = call(ddb.batch_write_item, RequestItems={T: [{"PutRequest": {"Item": {"pk": {"S": f"b{i}"}, "sk": {"S": "v1"}}}}
                                                        for i in range(26)]})
    yield "dynamodb", "batch-write, 26 items", o, None
    o, _ = call(ddb.get_item, TableName=n["missing"], Key={"pk": item["pk"], "sk": item["sk"]})
    yield "dynamodb", "get-item, missing table", o, None
    o, r = call(ddb.delete_table, TableName=T)
    yield "dynamodb", "delete-table", o, r and {"TableStatus": r["TableDescription"]["TableStatus"]}

    # ---- S3 ----
    B = n["bucket"]
    loc = {"CreateBucketConfiguration": {"LocationConstraint": AWS_REGION}}
    o, _ = call(s3.create_bucket, Bucket=B)
    yield "s3", "create-bucket, no location", o, None
    o, r = call(s3.create_bucket, Bucket=B, **loc)
    yield "s3", "create-bucket", o, r and {"Location": r.get("Location")}
    o, _ = call(s3.create_bucket, Bucket=B, **loc)
    yield "s3", "create-bucket again", o, None
    o, _ = call(s3.create_bucket, Bucket="test", **loc)
    yield "s3", "create-bucket 'test' (taken)", o, None
    if o["ok"]:                      # only the emulator lets you have it: give it back
        call(s3.delete_bucket, Bucket="test")
    o, _ = call(s3.create_bucket, Bucket="Bad_Name", **loc)
    yield "s3", "create-bucket 'Bad_Name'", o, None
    body = b"hello from the parity test\n"
    o, r = call(s3.put_object, Bucket=B, Key="hello.txt", Body=body, ContentType="text/plain")
    yield "s3", "put-object", o, r and {"ETag": r["ETag"]}
    wrong = base64.b64encode(hashlib.md5(b"something else").digest()).decode()
    o, _ = call(s3.put_object, Bucket=B, Key="bad.txt", Body=body, ContentMD5=wrong)
    yield "s3", "put-object, wrong Content-MD5", o, None
    o, r = call(s3.get_object, Bucket=B, Key="hello.txt")
    yield "s3", "get-object", o, r and {"Body": r["Body"].read().decode(), "ContentLength": r["ContentLength"],
                                         "ContentType": r["ContentType"], "ETag": r["ETag"]}
    o, r = call(s3.get_object, Bucket=B, Key="hello.txt", Range="bytes=0-4")
    yield "s3", "get-object, range 0-4", o, r and {"Body": r["Body"].read().decode(), "ContentRange": r.get("ContentRange")}
    o, _ = call(s3.get_object, Bucket=B, Key="nope.txt")
    yield "s3", "get-object, missing key", o, None
    o, _ = call(s3.head_object, Bucket=B, Key="nope.txt")
    yield "s3", "head-object, missing key", o, None
    o, r = call(s3.list_objects_v2, Bucket=B)
    yield "s3", "list-objects-v2", o, r and {"KeyCount": r["KeyCount"], "Keys": [x["Key"] for x in r.get("Contents", [])]}
    o, _ = call(s3.delete_bucket, Bucket=B)
    yield "s3", "delete-bucket, not empty", o, None
    o, _ = call(s3.get_object, Bucket=n["missing"], Key="x")
    yield "s3", "get-object, missing bucket", o, None
    o, _ = call(s3.delete_object, Bucket=B, Key="hello.txt")
    yield "s3", "delete-object", o, None
    o, _ = call(s3.delete_bucket, Bucket=B)
    yield "s3", "delete-bucket", o, None

    # ---- SQS ----
    o, r = call(sqs.create_queue, QueueName=n["dlq"])
    dlq = r and r["QueueUrl"]
    yield "sqs", "create-queue (DLQ)", o, r and {"QueueUrl": r["QueueUrl"]}
    o, r = call(sqs.get_queue_attributes, QueueUrl=dlq, AttributeNames=["QueueArn"])
    dlq_arn = r and r["Attributes"]["QueueArn"]
    yield "sqs", "get-queue-attributes", o, r and {"QueueArn": dlq_arn}
    o, r = call(sqs.create_queue, QueueName=n["queue"], Attributes={
        "VisibilityTimeout": "2",
        "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": "1"})})
    q = r and r["QueueUrl"]
    yield "sqs", "create-queue, redrive to DLQ", o, None
    o, _ = call(sqs.create_queue, QueueName=n["queue"] + ".fifo")
    yield "sqs", "create-queue '.fifo' without FifoQueue", o, None
    o, r = call(sqs.send_message, QueueUrl=q, MessageBody="order#1 paid")
    yield "sqs", "send-message", o, r and {"MD5OfMessageBody": r["MD5OfMessageBody"]}
    o, _ = call(sqs.send_message, QueueUrl=q, MessageBody="x", DelaySeconds=1000)
    yield "sqs", "send-message, DelaySeconds=1000", o, None
    rx = dict(QueueUrl=q, AttributeNames=["ApproximateReceiveCount"], MaxNumberOfMessages=1)
    o, r = call(sqs.receive_message, WaitTimeSeconds=2, **rx)
    m = (r or {}).get("Messages", [])
    yield "sqs", "receive-message", o, r is not None and {"Count": len(m), "Body": m[0]["Body"] if m else None,
                                                          "ReceiveCount": m[0]["Attributes"]["ApproximateReceiveCount"] if m else None}
    o, r = call(sqs.receive_message, WaitTimeSeconds=0, **rx)
    yield "sqs", "receive again, still invisible", o, r is not None and {"Count": len(r.get("Messages", []))}
    time.sleep(3)
    o, r = call(sqs.receive_message, WaitTimeSeconds=3, **rx)
    yield "sqs", "receive after timeout (max 1)", o, r is not None and {"Count": len(r.get("Messages", []))}
    o, r = call(sqs.receive_message, QueueUrl=dlq, WaitTimeSeconds=10, AttributeNames=["ApproximateReceiveCount"])
    m = (r or {}).get("Messages", [])
    yield "sqs", "receive from the DLQ", o, r is not None and {"Count": len(m), "Body": m[0]["Body"] if m else None,
                                                               "ReceiveCount": m[0]["Attributes"]["ApproximateReceiveCount"] if m else None}
    o, _ = call(sqs.get_queue_url, QueueName=n["missing"])
    yield "sqs", "get-queue-url, missing queue", o, None
    for url in (q, dlq):
        if url:
            o, _ = call(sqs.delete_queue, QueueUrl=url)
    yield "sqs", "delete-queue", o, None


def cleanup(c, n):
    """Best-effort removal of anything a failed run left on real AWS."""
    ddb, s3, sqs = c["dynamodb"], c["s3"], c["sqs"]
    call(ddb.delete_table, TableName=n["table"])
    for b in (n["bucket"], "test"):
        o, r = call(s3.list_objects_v2, Bucket=b)
        if o["ok"] and b != "test":
            for x in r.get("Contents", []):
                call(s3.delete_object, Bucket=b, Key=x["Key"])
            call(s3.delete_bucket, Bucket=b)
    for name in (n["queue"], n["dlq"]):
        o, r = call(sqs.get_queue_url, QueueName=name)
        if o["ok"]:
            call(sqs.delete_queue, QueueUrl=r["QueueUrl"])


def run(target, clients, names, account=None):
    banner(f"{target}: DynamoDB, S3, SQS")
    rows, t0 = [], time.monotonic()
    try:
        for svc, step, o, view in steps(clients, names):
            rows.append({"service": svc, "step": step, **o, "view": view})
            if o["ok"]:
                print(f"  {GREEN}ok {RESET} {svc:9s} {step:40s} {o['status']}  {DIM}{o['ms']:8.1f} ms{RESET}", flush=True)
            else:
                print(f"  {YELLOW}err{RESET} {svc:9s} {step:40s} {o['status']}  {DIM}{o['ms']:8.1f} ms{RESET}  {o['code']}", flush=True)
    finally:
        if target == "aws":
            cleanup(clients, names)
    total = time.monotonic() - t0
    print(f"  {BOLD}{target}: {len(rows)} calls in {total:.1f} s{RESET}")
    OUT.mkdir(exist_ok=True)
    (OUT / f"{target}.json").write_text(json.dumps(redact({"target": target, "seconds": round(total, 1), "rows": rows},
                                                          extra=[account]), indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["emu", "aws"])
    ap.add_argument("--port", type=int, default=9297)
    a = ap.parse_args()
    sfx = secrets.token_hex(3)
    names = {"table": f"{PREFIX}-orders-{sfx}", "bucket": f"{PREFIX}-{sfx}", "queue": f"{PREFIX}-jobs-{sfx}",
             "dlq": f"{PREFIX}-jobs-dlq-{sfx}", "missing": f"{PREFIX}-missing-{sfx}"}
    print(f"{DIM}names end in -{sfx}; region {AWS_REGION} on both sides{RESET}")
    if a.only in (None, "emu"):
        run("emu", {s: emu_client(s, a.port) for s in ("dynamodb", "s3", "sqs")}, names)
    if a.only in (None, "aws"):
        run("aws", {s: aws_client(s) for s in ("dynamodb", "s3", "sqs")}, names, account=real_account())


if __name__ == "__main__":
    main()
