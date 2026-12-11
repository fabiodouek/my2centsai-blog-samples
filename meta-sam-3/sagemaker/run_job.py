"""Run one of the tests as an Amazon SageMaker training job: a GPU for exactly as long as the test takes,
billed per second, with no instance or notebook to remember to stop.

usage: python sagemaker/run_job.py --bucket BUCKET --role ROLE_ARN [--instance ml.g6e.xlarge] \
           -- python 03_tracking_bench.py media/toronto10.mp4

It uploads this folder (with media/ and checkpoints/, if present) to s3://BUCKET/meta-sam-3/<job>/code/,
starts the job on the AWS PyTorch 2.8 training image, runs setup.sh and then your command in the folder,
and tails the logs. Results written to $OUT land in s3://BUCKET/meta-sam-3/<job>/output/.../output.tar.gz.
Your account needs a quota for "<instance> for training job usage" (Service Quotas, SageMaker).
"""

import argparse
import os
import shlex
import time
from pathlib import Path

import boto3

IMAGE = "763104351884.dkr.ecr.{region}.amazonaws.com/pytorch-training:2.8.0-gpu-py312-cu129-ubuntu22.04-sagemaker"
HERE = Path(__file__).resolve().parent.parent


def upload(s3, bucket, prefix):
    for p in HERE.rglob("*"):
        rel = p.relative_to(HERE).parts
        if p.is_file() and not any(x in rel for x in ("results", "__pycache__", ".git", "sagemaker")):
            s3.upload_file(str(p), bucket, f"{prefix}/{p.relative_to(HERE)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bucket", required=True)
    ap.add_argument("--role", required=True, help="a SageMaker execution role that can read and write the bucket")
    ap.add_argument("--instance", default="ml.g6e.xlarge")
    ap.add_argument("--max-minutes", type=int, default=90)
    ap.add_argument("--region", default=os.environ.get("AWS_REGION", "us-east-1"))
    ap.add_argument("--ckpt-s3", help="s3://... prefix holding sam3.pt and sam3.1_multiplex.pt (uploaded once), "
                                      "instead of a checkpoints/ folder sent with every job")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        raise SystemExit("give the command to run after --")
    job = f"sam3-{int(time.time())}"
    prefix = f"meta-sam-3/{job}"
    s3 = boto3.client("s3", region_name=a.region)
    sm = boto3.client("sagemaker", region_name=a.region)
    upload(s3, a.bucket, f"{prefix}/code")
    ckpt_dir = "/opt/ml/input/data/ckpt" if a.ckpt_s3 else "/opt/run/checkpoints"
    # each container argument is limited to 256 characters, so the command goes in a script next to the code
    script = ("set -e\ncp -r /opt/ml/input/data/code /opt/run\ncd /opt/run\nbash setup.sh\n"
              f"export SAM3_CKPT_DIR={ckpt_dir} OUT=/opt/ml/output/data\n" + shlex.join(cmd) + "\n")
    s3.put_object(Bucket=a.bucket, Key=f"{prefix}/code/job.sh", Body=script.encode())
    channels = [{"ChannelName": "code", "DataSource": {"S3DataSource": {
        "S3DataType": "S3Prefix", "S3Uri": f"s3://{a.bucket}/{prefix}/code/", "S3DataDistributionType": "FullyReplicated"}}}]
    if a.ckpt_s3:
        channels.append({"ChannelName": "ckpt", "DataSource": {"S3DataSource": {
            "S3DataType": "S3Prefix", "S3Uri": a.ckpt_s3.rstrip("/") + "/", "S3DataDistributionType": "FullyReplicated"}}})
    sm.create_training_job(
        TrainingJobName=job, RoleArn=a.role,
        AlgorithmSpecification={"TrainingImage": IMAGE.format(region=a.region), "TrainingInputMode": "File",
                                "ContainerEntrypoint": ["bash", "/opt/ml/input/data/code/job.sh"]},
        InputDataConfig=channels,
        OutputDataConfig={"S3OutputPath": f"s3://{a.bucket}/{prefix}/output/"},
        ResourceConfig={"InstanceType": a.instance, "InstanceCount": 1, "VolumeSizeInGB": 100},
        StoppingCondition={"MaxRuntimeInSeconds": a.max_minutes * 60})
    print(f"started {job} on {a.instance}")
    logs, token, stream = boto3.client("logs", region_name=a.region), None, None
    while True:
        time.sleep(15)
        d = sm.describe_training_job(TrainingJobName=job)
        if stream is None:
            s = logs.describe_log_streams(logGroupName="/aws/sagemaker/TrainingJobs", logStreamNamePrefix=job).get("logStreams", [])
            stream = s[0]["logStreamName"] if s else None
        if stream:
            kw = {"nextToken": token} if token else {"startFromHead": True}
            r = logs.get_log_events(logGroupName="/aws/sagemaker/TrainingJobs", logStreamName=stream, **kw)
            for e in r["events"]:
                print(e["message"])
            token = r["nextForwardToken"]
        if d["TrainingJobStatus"] in ("Completed", "Failed", "Stopped"):
            print(d["TrainingJobStatus"], d.get("FailureReason", ""), f"billable {d.get('BillableTimeInSeconds')} s")
            print(f"results: s3://{a.bucket}/{prefix}/output/{job}/output/output.tar.gz")
            break


if __name__ == "__main__":
    main()
