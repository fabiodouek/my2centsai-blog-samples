"""CodeBuild list prices in us-east-1 (AWS Price List, CodeBuild offer, version 20261209102512,
effective 2026-12-01) and the billing rule of each compute mode.

- EC2 on-demand: per minute, rounded up, from the time the build is submitted.
- Lambda (the console's "Lambda Event Function"): per second, rounded up, from submit.
- Lambda MicroVM: per second, rounded up, from the time the build starts provisioning,
  with a 60-second minimum; the base size for the whole build, plus vCPU and memory above
  the base only while the build uses them.
"""
import math

MICROVM_VCPU_SECOND = 0.0000332333   # Build-Sec:Linux:MicroVM:arm.vCPU-Second
MICROVM_GB_SECOND = 0.0000044        # Build-Sec:Linux:MicroVM:arm.Memory-GB-Second
MICROVM_MIN_SECONDS = 60

EC2_PER_MINUTE = {                   # Build-Min:<ARM|Linux>:g1.<size>
    "BUILD_GENERAL1_SMALL/ARM": 0.0034,
    "BUILD_GENERAL1_MEDIUM/ARM": 0.007,
    "BUILD_GENERAL1_LARGE/ARM": 0.015,
    "BUILD_GENERAL1_SMALL/LINUX": 0.005,
    "BUILD_GENERAL1_MEDIUM/LINUX": 0.01,
}
LAMBDA_PER_SECOND = {"BUILD_LAMBDA_1GB": 0.00001, "BUILD_LAMBDA_2GB": 0.00002, "BUILD_LAMBDA_4GB": 0.00004}


def microvm_base_per_second(vcpu, gb):
    return vcpu * MICROVM_VCPU_SECOND + gb * MICROVM_GB_SECOND


def ec2_cost(seconds_from_submit, compute_type, arch):
    minutes = math.ceil(seconds_from_submit / 60)
    return minutes * EC2_PER_MINUTE[f"{compute_type}/{arch}"], minutes * 60


def lambda_cost(seconds_from_submit, compute_type):
    billed = math.ceil(seconds_from_submit)
    return billed * LAMBDA_PER_SECOND[compute_type], billed


def microvm_cost(seconds_from_provisioning, base_vcpu, base_gb, vcpu_s_above=0.0, gb_s_above=0.0):
    """Base for the billed duration, plus the measured use above the base."""
    billed = max(MICROVM_MIN_SECONDS, math.ceil(seconds_from_provisioning))
    base = billed * microvm_base_per_second(base_vcpu, base_gb)
    burst = vcpu_s_above * MICROVM_VCPU_SECOND + gb_s_above * MICROVM_GB_SECOND
    return base, burst, billed


if __name__ == "__main__":
    for v, g in [(0.25, 0.5), (0.5, 1), (1, 2), (2, 4), (4, 8)]:
        print(f"MicroVM base {v} vCPU / {g} GB: ${microvm_base_per_second(v, g) * 60:.6f} per minute")
    for k, r in EC2_PER_MINUTE.items():
        print(f"EC2 {k}: ${r} per minute")
