"""Write local processing artifacts and optionally upload them to S3."""

import json
import os
from pathlib import Path
import shutil


def write_artifacts(
    document_id: str,
    original: Path,
    blocks: list,
    chunks: list[dict],
    output: Path,
    *,
    copy_raw: bool = True,
) -> dict[str, Path]:
    raw_dir = output / "raw" / document_id
    extracted_dir = output / "extracted"
    chunks_dir = output / "chunks"
    raw_dir.mkdir(parents=True, exist_ok=True)
    extracted_dir.mkdir(parents=True, exist_ok=True)
    chunks_dir.mkdir(parents=True, exist_ok=True)

    raw_path = raw_dir / original.name
    if copy_raw and original.resolve() != raw_path.resolve():
        shutil.copy2(original, raw_path)
    extracted_path = extracted_dir / f"{document_id}.jsonl"
    with extracted_path.open("w", encoding="utf-8", newline="\n") as handle:
        for block in blocks:
            handle.write(json.dumps({"text": block.text, "section": block.section, "page": block.page}, ensure_ascii=False) + "\n")
    chunks_path = chunks_dir / f"{document_id}.jsonl"
    with chunks_path.open("w", encoding="utf-8", newline="\n") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    return {"raw": raw_path, "extracted": extracted_path, "chunks": chunks_path}


def upload_artifacts(paths: dict[str, Path], *, include_raw: bool = True) -> None:
    bucket = os.environ.get("BGA_S3_BUCKET", "").strip()
    if not bucket:
        raise ValueError("Set BGA_S3_BUCKET before using --upload.")
    try:
        import boto3
    except ImportError as exc:
        raise RuntimeError("Install optional AWS dependencies with: pip install -r requirements-aws.txt") from exc

    prefix = os.environ.get("BGA_S3_PREFIX", "").strip("/")
    client = boto3.client("s3")
    for category, path in paths.items():
        if category == "raw" and not include_raw:
            continue
        category_parts = (path.parent.name, path.name) if category == "raw" else (path.name,)
        key = "/".join(part for part in (prefix, category, *category_parts) if part)
        client.upload_file(str(path), bucket, key)
