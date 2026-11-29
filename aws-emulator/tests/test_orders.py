import pytest
from botocore.exceptions import ClientError

from app.orders import DuplicateOrder, Orders


def drain(orders):
    while orders.process_one():
        pass


def test_order_ships_with_a_receipt(orders, order_id):
    orders.place(order_id, "keyboard", 2)
    drain(orders)
    assert orders.receipt(order_id) == {"order_id": order_id, "item": "keyboard", "qty": 2}


def test_same_order_id_twice_is_refused(orders, order_id):
    orders.place(order_id, "mouse", 1)
    with pytest.raises(DuplicateOrder):
        orders.place(order_id, "mouse", 1)
    drain(orders)


def test_redelivered_message_ships_once(orders, order_id):
    orders.place(order_id, "monitor", 1)
    orders.sqs.send_message(QueueUrl=orders.queue_url, MessageBody=f'{{"order_id": "{order_id}"}}')
    drain(orders)
    assert orders.receipts().count(f"receipts/{order_id}.json") == 1
    item = orders.ddb.get_item(TableName="orders", Key={"pk": {"S": order_id}})["Item"]
    assert item["state"]["S"] == "shipped"


def test_missing_receipt_is_no_such_key(orders):
    with pytest.raises(ClientError) as e:
        orders.receipt("never-placed")
    assert e.value.response["Error"]["Code"] == "NoSuchKey"


def test_wrong_table_fails_like_aws(orders, order_id):
    broken = Orders(orders.ddb, orders.sqs, orders.s3, "ordres", orders.queue_url, orders.bucket)
    with pytest.raises(ClientError) as e:
        broken.place(order_id, "typo", 1)
    assert e.value.response["Error"]["Code"] == "ResourceNotFoundException"


def test_unprocessed_message_comes_back(orders, order_id):
    """A message received but not deleted is visible again after the queue's 1 s visibility timeout."""
    orders.place(order_id, "cable", 3)
    first = orders.sqs.receive_message(QueueUrl=orders.queue_url, WaitTimeSeconds=1)["Messages"]
    assert orders.sqs.receive_message(QueueUrl=orders.queue_url).get("Messages", []) == []
    again = orders.sqs.receive_message(QueueUrl=orders.queue_url, WaitTimeSeconds=3)["Messages"]
    assert again[0]["MessageId"] == first[0]["MessageId"]
    drain(orders)
