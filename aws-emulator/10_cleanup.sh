#!/usr/bin/env bash
# Stop every emulator these scripts started, delete their folders, and check real AWS for anything
# 03_parity.py left behind (it deletes its own resources; this is the safety net).
#   ./10_cleanup.sh            # containers, folders, real-AWS check
#   ./10_cleanup.sh --image    # also delete the aws-emulator image
set -uo pipefail
cd "$(dirname "$0")"
unset AWS_ENDPOINT_URL AWS_SHARED_CREDENTIALS_FILE AWS_CONFIG_FILE AWS_CA_BUNDLE AWS_DISABLE_HOST_PREFIX_INJECTION
REGION=${PARITY_REGION:-us-west-2}
h() { echo -e "\n\033[1;36m== $* ==\033[0m"; }

h "emulators"
ids=$(docker ps -q --filter label=m2c-aws-emulator=1)
[ -n "$ids" ] && docker stop -t 10 $ids >/dev/null
echo "  stopped: $(echo $ids | wc -w | tr -d ' '), still running: $(docker ps -q --filter label=m2c-aws-emulator=1 | wc -l | tr -d ' ')"
find "$HOME/.aws/emulator" -mindepth 1 -maxdepth 1 -type d -empty -delete 2>/dev/null
echo "  ~/.aws/emulator now holds: $(ls "$HOME/.aws/emulator" 2>/dev/null | wc -l | tr -d ' ') folders"
if [ "${1:-}" = "--image" ]; then
  docker image rm aws-emulator >/dev/null && echo "  image aws-emulator deleted"
fi

h "real AWS, $REGION: anything named m2c-emu-parity-*"
for b in $(aws s3api list-buckets --query "Buckets[?starts_with(Name,'m2c-emu-parity')].Name" --output text); do
  aws s3 rb "s3://$b" --force >/dev/null && echo "  deleted bucket $b"
done
for t in $(aws dynamodb list-tables --region "$REGION" --query "TableNames[?starts_with(@,'m2c-emu-parity')]" --output text); do
  aws dynamodb delete-table --region "$REGION" --table-name "$t" >/dev/null && echo "  deleted table $t"
done
for q in $(aws sqs list-queues --region "$REGION" --queue-name-prefix m2c-emu-parity --query QueueUrls --output text); do
  [ "$q" != "None" ] && aws sqs delete-queue --region "$REGION" --queue-url "$q" && echo "  deleted queue ${q##*/}"
done
echo "  buckets: $(aws s3api list-buckets --query "length(Buckets[?starts_with(Name,'m2c-emu-parity')])")," \
     "tables: $(aws dynamodb list-tables --region "$REGION" --query "length(TableNames[?starts_with(@,'m2c-emu-parity')])")," \
     "queues: $(aws sqs list-queues --region "$REGION" --queue-name-prefix m2c-emu-parity --query 'length(QueueUrls || `[]`)')"
