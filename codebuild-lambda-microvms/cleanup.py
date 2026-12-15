"""Delete everything bench.py created: the m2c-bench-* projects, their log groups and the service role."""
import os

import boto3

session = boto3.Session(region_name=os.environ.get("AWS_REGION", "us-east-1"))
cb, logs, iam = session.client("codebuild"), session.client("logs"), session.client("iam")
PREFIX, ROLE = "m2c-bench", "m2c-codebuild-bench"

projects = [p for page in cb.get_paginator("list_projects").paginate() for p in page["projects"] if p.startswith(PREFIX + "-")]
for name in projects:
    cb.delete_project(name=name)
    print("deleted project", name)

groups = [g["logGroupName"] for page in logs.get_paginator("describe_log_groups").paginate(logGroupNamePrefix=f"/aws/codebuild/{PREFIX}-")
          for g in page["logGroups"]]
for g in groups:
    logs.delete_log_group(logGroupName=g)
    print("deleted log group", g)

try:
    for name in iam.list_role_policies(RoleName=ROLE)["PolicyNames"]:
        iam.delete_role_policy(RoleName=ROLE, PolicyName=name)
    iam.delete_role(RoleName=ROLE)
    print("deleted role", ROLE)
except iam.exceptions.NoSuchEntityException:
    print("role already gone")

left = [p for page in cb.get_paginator("list_projects").paginate() for p in page["projects"] if p.startswith(PREFIX + "-")]
print("projects left:", left)
