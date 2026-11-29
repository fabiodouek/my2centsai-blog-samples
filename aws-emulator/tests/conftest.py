"""Every test session gets its own emulator on a free port, started before the first test and
stopped after the last, so nothing is shared with other sessions, agents or CI jobs."""

import socket
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from common import emu_client, start_emulator, stop_emulator  # noqa: E402
from app.orders import Orders  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def emulator():
    port = free_port()
    start_emulator(port, extra=["--idle-timeout", "600"])   # stops itself if a crashed run never stops it
    yield port
    stop_emulator(port)


@pytest.fixture(scope="session")
def clients(emulator):
    return {s: emu_client(s, emulator) for s in ("dynamodb", "sqs", "s3")}


@pytest.fixture(scope="session")
def orders(clients):
    ddb, sqs, s3 = clients["dynamodb"], clients["sqs"], clients["s3"]
    ddb.create_table(TableName="orders", BillingMode="PAY_PER_REQUEST",
                     KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
                     AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}])
    ddb.get_waiter("table_exists").wait(TableName="orders", WaiterConfig={"Delay": 1})
    q = sqs.create_queue(QueueName="orders-work", Attributes={"VisibilityTimeout": "1"})["QueueUrl"]
    s3.create_bucket(Bucket="receipts", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    return Orders(ddb, sqs, s3, "orders", q, "receipts")


@pytest.fixture
def order_id():
    return f"o-{uuid.uuid4().hex[:8]}"
