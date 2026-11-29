"""A tiny order service to test against the emulator: orders in DynamoDB, work in SQS, receipts in S3."""

import json

from botocore.exceptions import ClientError


class DuplicateOrder(Exception):
    pass


class Orders:
    def __init__(self, ddb, sqs, s3, table, queue_url, bucket):
        self.ddb, self.sqs, self.s3 = ddb, sqs, s3
        self.table, self.queue_url, self.bucket = table, queue_url, bucket

    def place(self, order_id, item, qty):
        """Store the order once (a second order with the same id is refused) and queue it."""
        try:
            self.ddb.put_item(TableName=self.table, ConditionExpression="attribute_not_exists(pk)",
                              Item={"pk": {"S": order_id}, "item": {"S": item}, "qty": {"N": str(qty)},
                                    "state": {"S": "new"}})
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise DuplicateOrder(order_id) from e
            raise
        self.sqs.send_message(QueueUrl=self.queue_url, MessageBody=json.dumps({"order_id": order_id}))

    def process_one(self):
        """Take one message, write the receipt and mark the order shipped. A redelivered message
        for an order already shipped is dropped. Returns the order id, or None if the queue was empty."""
        msgs = self.sqs.receive_message(QueueUrl=self.queue_url, WaitTimeSeconds=1).get("Messages", [])
        if not msgs:
            return None
        msg = msgs[0]
        order_id = json.loads(msg["Body"])["order_id"]
        try:
            order = self.ddb.update_item(
                TableName=self.table, Key={"pk": {"S": order_id}},
                UpdateExpression="SET #s = :shipped", ConditionExpression="#s = :new",
                ExpressionAttributeNames={"#s": "state"},
                ExpressionAttributeValues={":new": {"S": "new"}, ":shipped": {"S": "shipped"}},
                ReturnValues="ALL_NEW")["Attributes"]
            receipt = {"order_id": order_id, "item": order["item"]["S"], "qty": int(order["qty"]["N"])}
            self.s3.put_object(Bucket=self.bucket, Key=f"receipts/{order_id}.json",
                               Body=json.dumps(receipt).encode(), ContentType="application/json")
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
        self.sqs.delete_message(QueueUrl=self.queue_url, ReceiptHandle=msg["ReceiptHandle"])
        return order_id

    def receipt(self, order_id):
        body = self.s3.get_object(Bucket=self.bucket, Key=f"receipts/{order_id}.json")["Body"].read()
        return json.loads(body)

    def receipts(self):
        r = self.s3.list_objects_v2(Bucket=self.bucket, Prefix="receipts/")
        return [x["Key"] for x in r.get("Contents", [])]
