#!/usr/bin/env python3
"""Print the starter prompts from prompts.md, or copy one to the clipboard (macOS).

usage: python3 prompts.py          # list them, numbered
       python3 prompts.py 3        # print prompt 3 and copy it with pbcopy if available
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

text = (Path(__file__).parent / "prompts.md").read_text()
prompts = re.findall(r"```text\n(.*?)\n```", text, re.S)

if len(sys.argv) == 1:
    for i, p in enumerate(prompts, 1):
        print(f"{i:>2}. {p}\n")
    sys.exit(0)

n = int(sys.argv[1])
if not 1 <= n <= len(prompts):
    sys.exit(f"pick 1 to {len(prompts)}")
print(prompts[n - 1])
if shutil.which("pbcopy"):
    subprocess.run(["pbcopy"], input=prompts[n - 1].encode(), check=True)
    print("(copied to the clipboard)")
