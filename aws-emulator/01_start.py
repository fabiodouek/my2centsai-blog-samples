"""Start one AWS Emulator in Docker on 127.0.0.1:9297 and report how long it took, its version
and its memory. Builds the image from docker/Dockerfile first if it isn't there.

    python 01_start.py            # then, in your shell: source emu-env.sh
    python 01_start.py --stop
"""

import argparse
import subprocess
import time

from common import (BOLD, DIM, IMAGE, RESET, banner, container_memory, emu_dir, emu_version, info, ok,
                    start_emulator, stop_emulator, HERE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9297)
    ap.add_argument("--stop", action="store_true")
    a = ap.parse_args()
    if a.stop:
        stop_emulator(a.port)
        left = len(list(emu_dir(a.port).iterdir())) if emu_dir(a.port).exists() else 0
        ok(f"stopped; files left in ~/.aws/emulator/{a.port}: {left}")
        return
    if not subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode == 0:
        banner("docker build (no prebuilt image is published)")
        t0 = time.monotonic()
        subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(HERE / "docker")], check=True)
        ok(f"image built in {time.monotonic() - t0:.0f} s")
    size = subprocess.run(["docker", "image", "inspect", IMAGE, "--format", "{{.Size}}"],
                          capture_output=True, text=True).stdout.strip()
    banner(f"docker run {IMAGE} -p {a.port}")
    secs = start_emulator(a.port)
    ok(f"healthy after {secs:.2f} s on https://127.0.0.1:{a.port}")
    info(f"version {emu_version(a.port)}, image {int(size) / 1e6:.0f} MB")
    time.sleep(2)
    info(f"memory at idle: {container_memory(a.port)}")
    info(f"files: {', '.join(sorted(p.name for p in emu_dir(a.port).iterdir()))}")
    print(f"\n  {BOLD}source emu-env.sh{RESET} {DIM}to point the AWS CLI and SDKs at it{RESET}")


if __name__ == "__main__":
    main()
