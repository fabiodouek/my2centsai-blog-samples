#!/bin/sh
# delete the log groups the sample leaves behind (runtime, Lambda, gateway)
for g in $(aws logs describe-log-groups --region "${AWS_REGION:-us-west-2}" --query "logGroups[?contains(logGroupName,'refundbox')].logGroupName" --output text); do
  aws logs delete-log-group --region "${AWS_REGION:-us-west-2}" --log-group-name "$g" && echo "deleted $g"
done
