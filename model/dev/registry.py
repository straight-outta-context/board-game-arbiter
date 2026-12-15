"""Add, list and score model versions in the registry (SageMaker Model Registry).

Run from the model/ folder:

    python -m dev.registry register --top-k 8 --note "wider retrieval"
    python -m dev.registry list
    python -m dev.registry record 2 ../evaluation/evaluation_results/rag_evaluation_<stamp>.json
    python -m dev.registry approve 2

register stores every setting, so a version keeps meaning the same thing when
the defaults in config.py change. A new version waits for approval; the README's
"Approve a version" section says what to check before running approve.
"""

import argparse
import json
from pathlib import Path

from arbiter import config, registry


def main():
    parser = argparse.ArgumentParser(description="Manage RAG model versions.")
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("register", help="add a version; unset options take config.py's values")
    add.add_argument("--prompt-arn", default=None)
    add.add_argument("--prompt-sha256", default=None)
    add.add_argument("--git-commit", default=None)
    add.add_argument("--answer-model-id", default=config.ANSWER_MODEL_ID)
    add.add_argument("--prompt-version", default=config.PROMPT_VERSION)
    add.add_argument("--top-k", type=int, default=config.TOP_K)
    add.add_argument("--temperature", type=float, default=config.TEMPERATURE)
    add.add_argument("--max-tokens", type=int, default=config.MAX_TOKENS)
    add.add_argument("--note", default="", help="what this version tries")

    commands.add_parser("list", help="every version with its settings and results")

    score = commands.add_parser("record", help="write an evaluation report's results onto a version")
    score.add_argument("version", type=int)
    score.add_argument("report", type=Path, help="a rag_evaluation_*.json from the harness")
    score.add_argument("--report-uri", help="durable S3 URI for the complete report")

    reject = commands.add_parser("reject", help="mark a failed candidate as rejected")
    reject.add_argument("version", type=int)

    approve = commands.add_parser("approve", help="approve a version, which starts its canary")
    approve.add_argument("version", type=int)

    args = parser.parse_args()
    if args.command == "register":
        settings = {
            name: getattr(args, name)
            for name in registry.SETTINGS
            if hasattr(args, name) and getattr(args, name) is not None
        }
        number = registry.register(settings, args.note)
        print(f"Registered version {number} in {registry.GROUP}, waiting for approval: {settings}")
    elif args.command == "list":
        import boto3

        client = boto3.client("sagemaker", region_name=config.REGION)
        for entry in registry.list_versions(client):
            stored = client.describe_model_package(ModelPackageName=entry["arn"])
            print(f"{entry['version']:>3}  {entry['status']:<22} "
                  f"{json.dumps(stored.get('CustomerMetadataProperties') or {}, sort_keys=True)}")
    elif args.command == "record":
        report = json.loads(args.report.read_text(encoding="utf-8"))
        tested = (report.get("model") or {}).get("model_version")
        if tested != args.version:
            raise SystemExit(
                f"That report tested model version {tested}, not {args.version}. "
                f"Run the harness with ARBITER_MODEL_VERSION={args.version} and --local."
            )
        summary = report["summary"]
        metrics = {
            "eval_pass_rate": summary["pass_rate"],
            "eval_passed": f"{summary['passed']}/{summary['total']}",
            "eval_latency_p95_ms": summary["latency_ms"]["p95"],
            "eval_use_retrieval": report["use_retrieval"],
            "eval_report": args.report.name,
        }
        if args.report_uri:
            metrics["eval_report_uri"] = args.report_uri
        registry.record(args.version, metrics)
        print(f"Recorded on version {args.version}: {metrics}")
    elif args.command == "approve":
        registry.set_approval(args.version, "Approved")
        print(f"Approved version {args.version}")
    else:
        registry.set_approval(args.version, "Rejected")
        print(f"Rejected version {args.version}")


if __name__ == "__main__":
    main()
