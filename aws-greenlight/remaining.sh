#!/bin/sh
# what is left of the refund sample in us-west-2
R=${AWS_REGION:-us-west-2}
s=$(aws cloudformation list-stacks --region $R --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE DELETE_IN_PROGRESS --query "length(StackSummaries[?StackName=='AgentCore-refundbox-default'])" --output text)
g=$(aws bedrock-agentcore-control list-gateways --region $R --query "length(items[?contains(name,'refundbox')])" --output text)
r=$(aws bedrock-agentcore-control list-agent-runtimes --region $R --query "length(agentRuntimes[?contains(agentRuntimeName,'refundbox')])" --output text)
l=$(aws logs describe-log-groups --region $R --query "length(logGroups[?contains(logGroupName,'refundbox')])" --output text)
echo "Remaining: stacks $s, gateways $g, runtimes $r, log groups $l"
