"""Build the ZIP used by the processor and indexer Lambdas in infra/modules/app/data_pipeline.tf.

Run it before terraform plan or apply (the deploy workflow does this):

    python data_pipeline/build_lambda.py
"""

from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_DIR = ROOT / "data_pipeline"
BUILD_DIR = PIPELINE_DIR / "build"
PACKAGE_DIR = BUILD_DIR / "lambda_package"
ZIP_PATH = BUILD_DIR / "lambda_package.zip"


def main() -> None:
    if sys.version_info < (3, 11):
        raise SystemExit("Build the Lambda package with Python 3.11 or newer.")
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    PACKAGE_DIR.mkdir(parents=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--target",
            str(PACKAGE_DIR),
            # Install wheels for the Lambda runtime (Python 3.12 on arm64), not this machine.
            "--platform",
            "manylinux2014_aarch64",
            "--implementation",
            "cp",
            "--python-version",
            "3.12",
            "--only-binary=:all:",
            "-r",
            str(PIPELINE_DIR / "requirements-lambda.txt"),
        ],
        check=True,
    )
    shutil.copytree(
        PIPELINE_DIR / "src" / "board_game_arbiter_ingest",
        PACKAGE_DIR / "board_game_arbiter_ingest",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(
        PIPELINE_DIR / "lambda_handlers",
        PACKAGE_DIR / "lambda_handlers",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(
        ROOT / "model" / "arbiter",
        PACKAGE_DIR / "arbiter",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in PACKAGE_DIR.rglob("*"):
            if path.is_file():
                archive.write(path, path.relative_to(PACKAGE_DIR))
    print(f"Lambda package ready: {ZIP_PATH}")


if __name__ == "__main__":
    main()