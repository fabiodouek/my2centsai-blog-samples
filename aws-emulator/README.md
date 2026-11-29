# AWS Emulator: First Look

Scripts that run [AWS Emulator](https://docs.aws.amazon.com/emulator/latest/userguide/what-is-service.html), AWS's local emulator of its own APIs, in Docker on a Mac, and check it against real AWS:

- starting it, and what it writes to `~/.aws/emulator/<port>/`
- the fidelity scores AWS publishes with each release
- 43 DynamoDB, S3 and SQS calls run against the emulator and against AWS, then diffed
- what a call it doesn't implement returns (501)
- who it lets in: signatures, IAM users made inside it, a bucket policy
- three emulators side by side, and what a restart keeps
- a small order service tested with pytest, one emulator per test session
- Terraform (AWS provider 5 and 6) and CloudFormation against it
- cleanup

Companion code for [AWS Emulator: First Impressions, Checked Against Real AWS](https://my2cents.ai/deep-dive/aws-emulator) on my2cents.ai. Every number in the post comes from these scripts, run on 2026-11-29 against emulator v1.0.821.

Video walkthrough: https://youtu.be/lT93hGb1DZY

## Prerequisites

- Docker. AWS publishes no image: `docker/Dockerfile` is the one from the user guide, with the Arm package for Apple silicon (use `aws-emulator-x86_64.rpm` on Intel). On Linux you can install the RPM or deb instead and skip Docker.
- Python 3.11+ and [uv](https://docs.astral.sh/uv/) (or plain `pip`).
- AWS CLI v2 (the user guide asks for 2.35.0 or later; v1 ignores the endpoint variables).
- Terraform 1.6+, for `09_iac.sh` only.
- Real AWS credentials, for the AWS half of `03_parity.py` only. It creates one on-demand DynamoDB table, one S3 bucket and two SQS queues in `us-west-2` (set `PARITY_REGION` to change it), all named `m2c-emu-parity-*`, and deletes them at the end of the run. They live for about 25 seconds and cost a fraction of a cent. `python 03_parity.py --only emu` needs no account.

## Setup

```bash
uv venv && uv pip install -e .
source .venv/bin/activate
python 01_start.py          # builds the image the first time, then starts an emulator on 127.0.0.1:9297
source emu-env.sh           # points the AWS CLI and boto3 in this shell at it
aws sts get-caller-identity # account 000000000000 means you're on the emulator
```

`emu-env.sh` sets the variables from the user guide's "Point the SDK at the emulator" page. Open a new shell (or unset them) before running anything against real AWS: with `AWS_ENDPOINT_URL` set, the AWS half of `03_parity.py` refuses to run.

The container runs with telemetry off (`EMULATOR_TELEMETRY=off`), a 2 GB memory cap and the port bound to `127.0.0.1` only. Without the address, `-p 9297:9297` publishes it to your whole network.

## Scripts

| Script | What it does | Needs AWS |
|---|---|---|
| `01_start.py` | Builds the image if needed, starts the emulator, prints time to healthy, version, image size, idle memory | no |
| `02_how_it_works.py` | The files in `~/.aws/emulator/9297/`, `sts get-caller-identity`, the health route, and the release's `scores.json.gz` summed per service | no |
| `03_parity.py` | 43 DynamoDB, S3 and SQS calls (successes and deliberate errors) against the emulator, then real AWS, saved to `results/` | yes (`--only emu`: no) |
| `04_diff.py` | Compares the two runs call by call: status, error code, error text, and selected response fields | no |
| `05_not_implemented.py` | Calls whole operations and single features the scores list as NotImplemented, plus an unknown service | no |
| `06_iam.py` | Unsigned and wrongly signed requests; IAM users with no policy and with a deny-all policy; a deny-all bucket policy | no |
| `07_isolation.py` | Three emulators on 9301 to 9303: separate keys and state; one stopped and restarted | no |
| `08_tests.sh` | pytest for `app/orders.py` (DynamoDB, SQS, S3). `tests/conftest.py` starts a fresh emulator on a free port per session | no |
| `09_iac.sh` | `iac/` with Terraform (provider 5.100.0, then 6.74.0) and CloudFormation (`iac/stack.yaml`), apply and destroy | no |
| `10_cleanup.sh` | Stops every emulator these scripts started, removes their folders, checks real AWS for leftovers (`--image` also deletes the image) | yes |

`common.py` holds the shared pieces: starting and stopping containers, boto3 clients for the emulator and for AWS, and redaction. Account IDs are replaced with `<account>` before anything is saved to `results/`.

## What the run on 2026-11-29 found

- **Start:** healthy 0.3 s after `docker run` (the first start after a build took 1.4 s), about 200 MiB of memory at idle. The image is 608 MB (2.1 GB unpacked) and built in 38 s.
- **Parity:** 39 of the 43 calls (18 of them error responses) matched AWS exactly: status, error code, error message, and the response fields compared. Two differed only by the endpoint in a URL. One had the same error code and the same 12,438-character message with two map keys in another order. One differed: creating a bucket named `test`, which someone else owns on AWS, succeeds in the emulator.
- **Not implemented:** HTTP 501 with code `NotImplemented` and a message naming the operation, also for single features of implemented operations (ListObjectsV2 with `OptionalObjectAttributes`, KMS Sign with an ML-DSA key, DynamoDB exports in ION). An unknown service gets 404 `UnknownService`.
- **IAM:** S3, DynamoDB and IAM denied users that had no policy or a deny-all policy; SQS allowed them. A deny-all bucket policy blocked even the emulator's own key. The user guide says not to rely on any of this, and it's right not to: it is partial.
- **Isolation:** three emulators came up in 0.9 s, each with its own keys and state. A key from one is refused by another. A restart gives new keys and an empty emulator.
- **Tests:** 6 tests in about 10 s, including starting the emulator.
- **IaC:** Terraform with AWS provider 5.100.0 created and destroyed all 5 resources. With 6.74.0, the S3 bucket failed: the provider reads bucket tags through S3 Control, at `000000000000.127.0.0.1`, which the user guide says can't reach the emulator. CloudFormation created and deleted the same stack in 8 s.

## Cleanup

```bash
./10_cleanup.sh --image
rm -rf ~/.aws/emulator    # optional: also the emulator's config.toml and telemetry ID, if any
```

## License

Apache 2.0. The emulator itself is CC0 1.0 (its `vendor/` directory is Apache 2.0).
