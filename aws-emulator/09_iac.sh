#!/usr/bin/env bash
# Terraform (AWS provider 5.100.0, then 6.74.0) and CloudFormation against the emulator on port 9297:
# create, inspect, destroy. Start the emulator first (python 01_start.py).
set -uo pipefail
cd "$(dirname "$0")"
source ./emu-env.sh 9297
export TF_IN_AUTOMATION=1 TF_INPUT=0 CHECKPOINT_DISABLE=1
h() { echo -e "\n\033[1;36m== $* ==\033[0m"; }

for v in v5 v6; do
  ver=$(grep -oE '[0-9]+\.[0-9]+\.[0-9]+' iac/$v/versions.tf)
  h "terraform apply, AWS provider $ver"
  terraform -chdir=iac/$v init >/dev/null || exit 1
  start=$(date +%s)
  timeout 300 terraform -chdir=iac/$v apply -auto-approve -no-color 2>&1 \
    | grep -E "Creation complete|Apply complete|^Error" | sed -E 's/ \[id=[^]]*\]//; s#(request send failed), Get "https://([^/]+)/.*#\1 to host \2#' \
    | sed -E 's/Error: listing tags for S3 \(Simple Storage\) Bucket \(([^)]*)\): operation error S3 Control: ListTagsForResource, .*(request send failed to host .*)/Error: bucket \1, S3 Control ListTagsForResource: \2/; s/^/  /'
  echo "  took $(( $(date +%s) - start )) s"
  timeout 300 terraform -chdir=iac/$v destroy -auto-approve -no-color 2>&1 \
    | grep -E "Destroy complete|^Error" | sed -E 's/Error: listing tags.*/destroy: the same S3 Control error, nothing destroyed/; s/^/  /'
done
# What a destroy that failed left behind, removed with the CLI.
aws s3 rb s3://m2c-tf-receipts --force >/dev/null 2>&1
aws dynamodb delete-table --table-name m2c-tf-orders >/dev/null 2>&1
for q in m2c-tf-work m2c-tf-work-dlq; do
  aws sqs delete-queue --queue-url "$AWS_ENDPOINT_URL/000000000000/$q" >/dev/null 2>&1
done
rm -f iac/v5/terraform.tfstate* iac/v6/terraform.tfstate*
aws dynamodb wait table-not-exists --table-name m2c-tf-orders

h "cloudformation deploy, the same resources"
start=$(date +%s)
timeout 300 aws cloudformation deploy --stack-name m2c-cfn --template-file iac/stack.yaml 2>&1 | grep -v '^$' | sed 's/^/  /'
echo "  took $(( $(date +%s) - start )) s"
aws cloudformation describe-stack-resources --stack-name m2c-cfn \
  --query 'StackResources[].[LogicalResourceId,ResourceType,ResourceStatus]' --output text 2>&1 | sed 's/^/  /'
q=$(aws cloudformation describe-stacks --stack-name m2c-cfn --query 'Stacks[0].Outputs[0].OutputValue' --output text)
echo "  redrive: $(aws sqs get-queue-attributes --queue-url "$q" --attribute-names RedrivePolicy \
  --query Attributes.RedrivePolicy --output text | sed 's/000000000000/<account>/')"
echo "  bucket versioning: $(aws s3api get-bucket-versioning --bucket m2c-cfn-receipts --query Status --output text)"
aws cloudformation delete-stack --stack-name m2c-cfn
timeout 120 aws cloudformation wait stack-delete-complete --stack-name m2c-cfn 2>&1 | sed 's/^/  /'
aws dynamodb wait table-not-exists --table-name m2c-cfn-orders
echo "  stack deleted; m2c-* tables left: $(aws dynamodb list-tables --query "length(TableNames[?starts_with(@,'m2c-')])")," \
     "queues: $(aws sqs list-queues --queue-name-prefix m2c- --query 'length(QueueUrls || `[]`)')," \
     "buckets: $(aws s3api list-buckets --query "length(Buckets[?starts_with(Name,'m2c-')])")"
