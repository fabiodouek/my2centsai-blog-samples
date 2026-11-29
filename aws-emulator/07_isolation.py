"""Three emulators side by side, each with its own port, keys and state; then stop one and start
it again. This is what lets parallel agents or CI jobs share a machine.

    python 07_isolation.py
"""

import time

from common import (BOLD, DIM, RESET, banner, call, container_memory, emu_client, emu_dir, emu_keys,
                    fingerprint, info, ok, bad, start_emulator, stop_emulator)

PORTS = [9301, 9302, 9303]


def files(port):
    return len(list(emu_dir(port).iterdir())) if emu_dir(port).exists() else 0


def main():
    banner("start three emulators")
    t0 = time.monotonic()
    for p in PORTS:
        secs = start_emulator(p)
        ok(f"port {p}: healthy after {secs:.2f} s, key {fingerprint(emu_keys(p)[0])}")
    info(f"all three up in {time.monotonic() - t0:.1f} s")

    banner("same bucket name in each, different content")
    for p in PORTS:
        s3 = emu_client("s3", p)
        s3.create_bucket(Bucket="shared-name", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        s3.put_object(Bucket="shared-name", Key="who.txt", Body=f"written on port {p}".encode())
    for p in PORTS:
        s3 = emu_client("s3", p)
        body = s3.get_object(Bucket="shared-name", Key="who.txt")["Body"].read().decode()
        n = len(s3.list_buckets()["Buckets"])
        ok(f"port {p}: who.txt = '{body}', {n} bucket")

    banner("one emulator's key on another")
    o, _ = call(emu_client("s3", 9302, keys=emu_keys(9301)).list_buckets)
    (ok if not o["ok"] else bad)(f"9301's key on port 9302: {o['status']} {o.get('code', 'allowed')}")

    for p in PORTS:
        info(f"port {p} memory: {container_memory(p)}")

    banner("stop 9302, start it again")
    old = fingerprint(emu_keys(9302)[0])
    stop_emulator(9302)
    ok(f"stopped: ~/.aws/emulator/9302 holds {files(9302)} files (keys, CA and config deleted)")
    secs = start_emulator(9302)
    new = fingerprint(emu_keys(9302)[0])
    ok(f"restarted in {secs:.2f} s, key {old} -> {new}")
    o, r = call(emu_client("s3", 9302).list_buckets)
    ok(f"port 9302 buckets after restart: {len(r['Buckets'])}")
    o, r = call(emu_client("s3", 9301).list_buckets)
    ok(f"port 9301 buckets, untouched: {len(r['Buckets'])}")

    banner("stop all three")
    for p in PORTS:
        stop_emulator(p)
    ok(f"files left in ~/.aws/emulator/93xx: {sum(files(p) for p in PORTS)}")


if __name__ == "__main__":
    main()
