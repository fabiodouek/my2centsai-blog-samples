#!/bin/sh
# dogwood explain on the policy set the latest checks ran on, with the gateway ARN shortened
: "${GREENLIGHT_WORKSPACE:?set GREENLIGHT_WORKSPACE to the folder that holds refundbox/}"
SKILL="${GREENLIGHT_SKILL:-$HOME/aws-greenlight-for-agents/plugins/greenlight-for-agents/skills/agent-policies}"
cd "$GREENLIGHT_WORKSPACE/refundbox" || exit 1
F=$(ls -t .greenlight/runs/*/checks/analyze-*/policy-set.dw | head -1)
sh "$SKILL/scripts/tool" dogwood explain \
  --policy-schema .greenlight/schema/actions.cedarschema --event-schema .greenlight/schema/events.dwschema "$F" \
  | sed -E 's#on the resource Gateway "arn:aws:bedrock-agentcore:[^"]*"#on the refund gateway#'
