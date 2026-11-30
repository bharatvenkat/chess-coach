"""Submit an RL run as a SageMaker training job.

Usage:
  python -m rl.launch --config rl/configs/run1.yaml [--smoke] [--dry-run]

Bundles the code and the prompt set, uploads the bundle to S3, and creates
one training job on the AWS PyTorch GPU image. Outputs land in
s3://<bucket>/chess-coach/runs/<job>/output/ (model.tar.gz with the LoRA
adapter, output.tar.gz with metrics, eval replies and the training log).

Every setting is in this file on purpose: no SageMaker SDK magic.
Follow a job with:
  aws logs tail /aws/sagemaker/TrainingJobs --log-stream-name-prefix <job> --follow
"""

from __future__ import annotations

import argparse
import io
import json
import re
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REGION = "us-east-1"
ROLE_PREFIX = "AmazonSageMaker-ExecutionRole-"  # the role SageMaker Studio setup creates
IMAGE = "763104351884.dkr.ecr.us-east-1.amazonaws.com/pytorch-training:2.10.0-gpu-py313-cu130-ubuntu22.04-sagemaker"
PREFIX = "chess-coach"

BUNDLE = [
    "coach/*.py",
    "rl/*.py",
    "rl/configs/*.yaml",
    "data/rl/L0.jsonl",
    "scripts/install_stockfish.sh",
    "scripts/install_tagger.sh",
    "generator/template/instruction.md",
]


def bundle_bytes() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for pattern in BUNDLE:
            for path in sorted(ROOT.glob(pattern)):
                tar.add(path, arcname=str(path.relative_to(ROOT)))
        tar.add(ROOT / "rl" / "requirements.txt", arcname="requirements.txt")
        tar.add(ROOT / "rl" / "sagemaker_entry.py", arcname="entry.py")
    return buf.getvalue()


def find_role(session) -> str:
    """The account's SageMaker execution role (kept out of the repo)."""
    for page in session.client("iam").get_paginator("list_roles").paginate():
        for role in page["Roles"]:
            if role["RoleName"].startswith(ROLE_PREFIX):
                return role["Arn"]
    raise SystemExit(f"no IAM role named {ROLE_PREFIX}* in this account")


def main() -> None:
    import boto3

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="tiny model, 2 steps: checks the container end to end")
    parser.add_argument("--instance", default="ml.g5.4xlarge")
    parser.add_argument("--max-hours", type=float, default=8.0, help="hard stop; caps the cost")
    parser.add_argument("--profile", help="AWS profile (default: $AWS_PROFILE)")
    parser.add_argument("--dry-run", action="store_true", help="build the bundle and print the request, submit nothing")
    args = parser.parse_args()

    import yaml

    name = yaml.safe_load(args.config.read_text())["name"] + ("-smoke" if args.smoke else "")
    # Job names allow only letters, digits and hyphens ("1.7b" -> "1-7b").
    job = re.sub(r"[^a-zA-Z0-9-]", "-", f"{name}-{time.strftime('%Y%m%d-%H%M%S')}")[:63]
    session = boto3.Session(profile_name=args.profile, region_name=REGION)
    account = session.client("sts").get_caller_identity()["Account"]
    bucket = f"sagemaker-{REGION}-{account}"
    code_key = f"{PREFIX}/code/{job}/sourcedir.tar.gz"
    role = find_role(session)

    bundle = bundle_bytes()
    request = {
        "TrainingJobName": job,
        "RoleArn": role,
        "AlgorithmSpecification": {"TrainingImage": IMAGE, "TrainingInputMode": "File"},
        # The training toolkit in the image reads these (values are JSON-encoded).
        "HyperParameters": {
            k: json.dumps(v)
            for k, v in {
                "sagemaker_program": "entry.py",
                "sagemaker_submit_directory": f"s3://{bucket}/{code_key}",
                "sagemaker_region": REGION,
                "config": str(args.config),
                "smoke": "true" if args.smoke else "false",
            }.items()
        },
        "OutputDataConfig": {"S3OutputPath": f"s3://{bucket}/{PREFIX}/runs/"},
        "ResourceConfig": {"InstanceType": args.instance, "InstanceCount": 1, "VolumeSizeInGB": 100},
        "StoppingCondition": {"MaxRuntimeInSeconds": int(args.max_hours * 3600)},
        "Environment": {"PYTHONUNBUFFERED": "1", "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"},
        "Tags": [{"Key": "project", "Value": "chess-coach"}],
    }
    print(f"bundle: {len(bundle) / 1e6:.1f} MB -> s3://{bucket}/{code_key}")
    print(json.dumps({k: v for k, v in request.items() if k != "RoleArn"}, indent=2))
    if args.dry_run:
        return

    session.client("s3").put_object(Bucket=bucket, Key=code_key, Body=bundle)
    session.client("sagemaker").create_training_job(**request)
    print(f"\nsubmitted {job}")
    print(f"console: https://{REGION}.console.aws.amazon.com/sagemaker/home?region={REGION}#/jobs/{job}")
    print(f"logs:    aws logs tail /aws/sagemaker/TrainingJobs --log-stream-name-prefix {job} --follow")


if __name__ == "__main__":
    main()
