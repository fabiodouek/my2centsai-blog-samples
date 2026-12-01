"""Run the refund sample's five scripted scenarios through the real agent and gateway."""
import json, re, uuid
from _gl import run, WS
calls = run("sample.scenarios", "show", "--phase", "post-policy")["calls"]
spec = json.load(open(WS + "/refundbox/app/agent/scenarios.json"))["scenarios"]
print(f"{'scenario':<24}{'tool calls':<50}{'gateway answer'}")
for c in calls:
    name = c["name"]
    sid = f"greenlight-post-policy-{name}-{uuid.uuid4().hex}"
    r = run("sample.new_agent", "invoke", "--workspace", WS, "--session-id", sid,
            "--payload", json.dumps(c["payload"]))
    steps = []
    for call in spec[name]["calls"]:
        a = call["arguments"]
        if call["tool"] == "lookup_order":
            steps.append(f"lookup {a['order_id']}")
        else:
            steps.append(f"refund {a['order_id']} ${a['amount_cents']/100:,.2f}")
    if r.get("kind") != "none":
        out = f"no outcome ({r.get('kind')})"
    else:
        body = json.loads(r["response"].split("data: ", 1)[1])
        res = body["results"]
        last = res[-1]
        out = "allowed" if all(x["status"] == "success" for x in res) else "DENIED"
        if out == "DENIED":
            txt = " ".join(t.get("text", "") for t in last.get("content", []))
            m = re.search(r"denied due to (pb_\w+?)(?:-\w+)?\]", txt)
            out += "  by " + (m.group(1) if m else txt.strip()[:50])
    print(f"{name:<24}{', then '.join(steps):<50}{out}")
