# AWS Greenlight: the refund sample, governed

Companion code for [AWS Greenlight: First Impressions from the Preview](https://www.my2cents.ai/deep-dive/aws-greenlight/) on my2cents.ai.

AWS Greenlight (preview, December 2026) turns an agent's rules into Dogwood policies, checks them with automated reasoning and enforces them on an Amazon Bedrock AgentCore Gateway. These scripts replay what the post shows on AWS's own refund sample agent (`refundbox`): the five scripted scenarios in log only and enforced, what the gateway would have denied, `check:` questions against the approved policies, and the teardown.

The scripts are thin: each one calls an action of the Greenlight plugin (`sh scripts/run <action>` in the plugin's skill folder) and only formats its JSON. The policies themselves are built by the plugin from the files in `governance/`.

## What's here

| File | What it does |
|---|---|
| `scenarios.py` | Runs the sample's five scenarios (`sample.new_agent invoke`) through the real runtime, box and gateway, and prints what the gateway answered, with the denying policy |
| `observe.py` | Greenlight's observe step (`agentcore.deploy observe`): what the policies denied, or would have denied in log only, since the deploy |
| `check.py checks/<file>.json` | Asks the approved policies a question (`services.check ask`) and prints the verdict, or the history that breaks it |
| `explain.sh` | `dogwood explain` on the policy set the latest checks ran on, in plain words |
| `delete-logs.sh`, `remaining.sh` | Teardown helpers: delete the log groups that outlive the stack, then count what is left |
| `checks/` | The three questions from the post: `no-lookup.json`, `over-500.json`, `refund-twice.json` |
| `governance/` | What the run used: the two requirements, the two properties and their checks, the translation record (`gate-requirements.json`) and the four approved policies (`policies.dw`), with your gateway ARN as `<GATEWAY_ARN>` |

## Prerequisites

- Mac (Apple Silicon) or Linux, an AWS account and a CLI profile, in a Region Greenlight supports. I used `us-west-2`.
- The Greenlight plugin: `curl -fsSL https://downloads.aws.com/aws-greenlight/plugins/LTS/latest/install.sh | bash` (toolkit 0.2.1 at the time), plus the dogwood CLI 1.1.0, built with Rust:
  ```bash
  rustup toolchain install 1.97.1
  cargo +1.97.1 install --locked --root ~/policy-builder-deps dogwood-cli@1.1.0
  ```
- For the sample: the AgentCore CLI 1.5.0 (`npm install -g @aws/agentcore@1.5.0`) and Strands Box 0.3.3 from its installer (`BOX_VERSION=0.3.3`; a source build lacks the packs the CLI needs).
- Python 3.11 or later. The scripts use the standard library only.

## Run it

1. In an empty folder, start Claude Code (or Codex, or Kiro with `kiro-cli chat --v3`) and ask `create a sample agent`. The plugin deploys `refundbox` through CloudFormation, with its policy engine in log only, then asks whether to add restrictive policies. Say yes: it builds them from the two requirements in `governance/requirements.txt`, runs the checks and asks you to approve version 1, then to deploy it in log only.
   - The sample agent's model is Claude Sonnet 5.5 on Bedrock. If your account has no agreement for it, the model calls fail, but the scenarios below don't use the model.
2. Point the scripts at that folder and run the scenarios in log only:
   ```bash
   export GREENLIGHT_WORKSPACE=/path/to/that/folder   # the one that holds refundbox/
   export AWS_REGION=us-west-2
   python3 scenarios.py
   python3 observe.py
   ```
   Every call goes through; observe lists the refunds the policies would have denied.
3. Ask the plugin to enforce (`Set refundgw to enforce`), then run the same two scripts again: without-lookup, different-order and over-limit are denied, and the message names the policy.
4. Ask the policies questions:
   ```bash
   python3 check.py checks/no-lookup.json      # ✓ Verified
   python3 check.py checks/over-500.json       # ✓ Verified
   python3 check.py checks/refund-twice.json   # ✗ Not verified: the cap is per refund
   ./explain.sh
   ```

## Clean up

Greenlight deletes nothing. The sample is one stack:

```bash
aws cloudformation delete-stack --stack-name AgentCore-refundbox-default --region us-west-2
aws cloudformation wait stack-delete-complete --stack-name AgentCore-refundbox-default --region us-west-2
./delete-logs.sh
./remaining.sh   # Remaining: stacks 0, gateways 0, runtimes 0, log groups 0
```

The first deploy also bootstraps CDK in the Region (`CDKToolkit`). Keep it if other CDK apps use it.

## Cost

My run, with the stack up about 1.5 hours, cost well under a dollar: the runtime, gateway, Lambda tools and logs at a few dozen calls. Greenlight showed no charge of its own in preview.
