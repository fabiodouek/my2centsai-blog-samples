"""Ask AWS Greenlight's check action a question about the approved policies."""
import json, os, sys
from _gl import run, PD, mask
spec = json.load(open(sys.argv[1]))
print(f"? {spec['question']}\n")
d = run("services.check", "ask", "--project-dir", PD, "--input", os.path.abspath(sys.argv[1]))
for a, c in zip(d["answers"], d["checks"]):
    print(f"{a['mark']} {a['label']}: {c['name']}")
    if c.get("table") and a["mark"] != "✓":
        print("\n  A history the policies allow:")
        for row in c["table"].splitlines():
            print("  " + row)
    if a["mark"] == "✓":
        print(f"  {c['holds']}.")
print("\n" + mask(d["checked"]))
