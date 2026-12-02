"""What the gateway recorded since the deploy: AWS Greenlight's observe action."""
from _gl import run, PD, mask
d = run("agentcore.deploy", "observe", "--project-dir", PD)
print(mask(d["replyText"]))
