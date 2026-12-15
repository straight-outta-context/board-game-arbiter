"""Command-line interface for local-first source ingestion."""

import argparse
from pathlib import Path
import sys

from .fetch import fetch_approved_source
from .manifest import load_manifest, validate_source
from .processor import metadata_from_manifest, process_document
from .storage import upload_artifacts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Process only approved, manifest-listed sources.")
    parser.add_argument("--manifest", type=Path, default=Path("data_pipeline/manifests/catan.json"))
    parser.add_argument("--output", type=Path, default=Path("data"))
    parser.add_argument("--source-id", help="Process one source ID; by default process all approved entries.")
    parser.add_argument(
        "--fetch-approved",
        action="store_true",
        help="Fetch exact source_url values only for approved entries with fetch_enabled=true.",
    )
    parser.add_argument("--upload", action="store_true", help="Upload raw/, extracted/, and chunks/ artifacts to S3.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    manifest_path = args.manifest.resolve()
    try:
        config, sources = load_manifest(manifest_path)
        if args.source_id:
            sources = [source for source in sources if source.source_id == args.source_id]
            if not sources:
                raise ValueError(f"No source_id {args.source_id!r} in {manifest_path}.")
        approved = [source for source in sources if source.approved]
        if not approved:
            raise ValueError("The manifest has no approved sources to process.")

        for source in approved:
            local_path = validate_source(source, manifest_path.parent)
            if args.fetch_approved and source.fetch_enabled:
                local_path = fetch_approved_source(source, manifest_path.parent)
            elif not local_path.is_file():
                raise FileNotFoundError(
                    f"Local file for {source.source_id!r} does not exist: {local_path}. "
                    "Use --fetch-approved if this source is enabled for URL fetching."
                )

            result = process_document(
                local_path,
                metadata_from_manifest(source, config),
                args.output.resolve(),
                chunk_size=config.chunk_size,
                chunk_overlap=config.chunk_overlap,
            )
            paths = result.artifact_paths
            print(
                f"{source.source_id}: {result.extracted_block_count} extracted blocks, "
                f"{result.chunk_count} chunks"
            )
            if args.upload:
                upload_artifacts(paths)
                print(f"Uploaded artifacts for {source.source_id} to S3.")
        return 0
    except Exception as exc:
        print(f"Ingestion failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
