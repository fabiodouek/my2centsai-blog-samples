# Prints one line, M2C_USAGE {...}: what the guest saw and what the build used, second by second,
# with the use above the project's base size (M2C_BASE_VCPU, M2C_BASE_GB) summed in vCPU-seconds and GB-seconds.
import json
import os

rows = [line.split("\t") for line in open("/tmp/m2c-usage.tsv") if line.strip()]
cpu = [float(r[1]) for r in rows] or [0.0]
mem = [float(r[2]) for r in rows] or [0.0]
base_vcpu = float(os.environ.get("M2C_BASE_VCPU", "0"))
base_gb = float(os.environ.get("M2C_BASE_GB", "0"))
with open("/proc/meminfo") as f:
    mem_total_gb = int(f.readline().split()[1]) / 1048576
print("M2C_USAGE " + json.dumps({
    "nproc": os.cpu_count(),
    "mem_total_gb": round(mem_total_gb, 2),
    "samples": len(rows),
    "cpu_seconds": round(sum(cpu), 1),
    "avg_vcpu": round(sum(cpu) / len(cpu), 2),
    "peak_vcpu": round(max(cpu), 2),
    "peak_mem_gb": round(max(mem), 2),
    "vcpu_s_above_base": round(sum(max(0.0, c - base_vcpu) for c in cpu), 1),
    "gb_s_above_base": round(sum(max(0.0, m - base_gb) for m in mem), 1),
}))
