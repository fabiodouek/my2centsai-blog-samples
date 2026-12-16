# Runs in the background for the whole build: once a second, how many vCPUs were busy
# (from /proc/stat) and how much memory was in use (MemTotal - MemAvailable).
import time


def cpu():
    with open("/proc/stat") as f:
        v = list(map(int, f.readline().split()[1:9]))
    return sum(v), v[3] + v[4]          # all jiffies, idle + iowait jiffies


def mem_used_gb():
    m = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, val = line.split(":")
            m[k] = int(val.split()[0])
    return (m["MemTotal"] - m["MemAvailable"]) / 1048576


total0, idle0 = cpu()
last = time.time()
with open("/tmp/m2c-usage.tsv", "w", buffering=1) as out:
    while True:
        time.sleep(1)
        total1, idle1 = cpu()
        now = time.time()
        busy_vcpu = ((total1 - total0) - (idle1 - idle0)) / 100.0 / (now - last)   # USER_HZ = 100
        out.write(f"{now:.2f}\t{busy_vcpu:.3f}\t{mem_used_gb():.3f}\n")
        total0, idle0, last = total1, idle1, now
