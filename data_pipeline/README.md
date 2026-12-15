# Data ingestion

The data bucket is defined in infra/modules/app/data_pipeline.tf, along with the rest of the pipeline. This contribution owns the S3 bucket and its storage settings. The dev and prod stacks use readable defaults board-game-arbiter-data-dev and board-game-arbiter-data-prod. To handle an S3 global-name collision, set the root Terraform variable data_bucket_name in that environment's tfvars.

The bucket holds originals and generated artifacts directly under `raw/`, `extracted/`, and `chunks/`. The API uploads each original to `raw/` and starts the processing workflow. The processor reads from `raw/` and writes extracted text and chunk JSONL to the other two prefixes.

The processor Lambda, indexer Lambda, state machine and their IAM roles are in `infra/modules/app/data_pipeline.tf`. Each upload runs:

    POST /v1/documents -> raw/<id>.<ext> -> StartExecution on bga-<env>-ingestion
      1. ProcessDocument (processor Lambda): raw/<id>.<ext> -> extracted/<id>.jsonl, chunks/<id>.jsonl
      2. IndexChunks (indexer Lambda): chunks/<id>.jsonl -> S3 Vectors index, via model/arbiter/index.py

Each step retries Lambda service errors three times. Any other error ends the run in `IngestionFailed`, with the error and cause visible in the Step Functions console. The execution is named after the `document_id`.

The indexer Lambda is limited to one concurrent execution so simultaneous uploads do not send overlapping embedding workloads to Bedrock. Additional indexer invocations are retried by Step Functions when Lambda reports a transient invocation throttle. Within an indexing run, Bedrock throttling and temporary service errors are retried with backoff by the model embedding code; if those retries are exhausted, the run fails and can be rerun.

Uploads can be PDF, plain text (.txt), or HTML (.html or .htm) files. The processor accepts unencrypted PDFs and PDFs that can be opened with a blank password. PDFs requiring a non-empty password still fail with a clear error. The Lambda package installs pypdf's `crypto` extra for encrypted PDF support.

## Connect the API to the processor

The API's document-upload handler should perform these steps after validating the uploaded file and request metadata:

1. Generate a `document_id` and upload the original file to the bucket exported as `data_bucket_name`, using a key under `raw/`, such as `raw/<document_id>.pdf`.
2. Call `StartExecution` on the deployed `data-ingestion` state machine, passing the bucket name, raw object key, document ID, and normalized metadata in the JSON input below.
3. Return the document ID and processing status to the caller. The state machine passes its input unchanged to `lambda_handlers.processor_handler.lambda_handler` and returns the processor result.

The processor Lambda should run the package built above with Python 3.12 and these environment variables (the prefixes and chunk settings can be configured to match the shared module):

    BGA_BUCKET=<data_bucket_name output>
    BGA_RAW_PREFIX=raw/
    BGA_EXTRACTED_PREFIX=extracted/
    BGA_CHUNKS_PREFIX=chunks/
    BGA_CHUNK_SIZE=1800
    BGA_CHUNK_OVERLAP=200

Example Step Functions input:

```json
{
  "document_id": "doc_example",
  "raw_bucket": "board-game-arbiter-data-dev",
  "raw_key": "raw/doc_example.pdf",
  "metadata": {
    "game_id": "catan",
    "game_name": "CATAN",
    "source_id": "catan-official-rules",
    "source_name": "CATAN Official Rules",
    "source_title": "CATAN Base Game Rules",
    "source_type": "official_rulebook",
    "authority": "official",
    "source_url": "https://example.org/rules",
    "source_version": null,
    "edition_id": null,
    "expansion_id": null,
    "player_count": {"min": 3, "max": 4},
    "language": "en"
  }
}
```

The processor requires `document_id`, `game_id`, `source_id`, `source_title`, and `authority`. It accepts unknown edition and player-count values as `null`; if `player_count` is provided, include both `min` and `max`. The API may accept a different public request shape, but it must resolve or add the required processor metadata before calling Step Functions. The processor returns `status: "chunked"`, the extracted block and chunk counts, and the `extracted_key` and `chunks_key` it wrote. The model indexer can then read chunk files from `s3://<bucket>/chunks/`.

### Indexing chunks

The `IndexChunks` step indexes each document automatically. `lambda_handlers/indexer_handler.py` calls the model's `arbiter.index.index_chunks` on that document's chunk file, the same code behind `python -m arbiter.index`. Re-indexing by hand still works from the `model/` folder:

    python -m pip install -r requirements.txt
    python -m arbiter.index s3://<bucket>/chunks/

### Unknown games

The indexer stops on any chunk whose `game_id` is not in `model/arbiter/games.json` (today: `catan`, `ticket-to-ride-europe`). The upload still lands in `raw/` and gets chunked, but the run fails at `IndexChunks`, so the document never becomes searchable.

The API doesn't accept a `game_id` yet. It builds one by slugifying `game_name` (see `_slug` in `api/gateway/src/handlers/documents.py`). That works for simple names like "Catan", but "Ticket to Ride: Europe" becomes `ticket-to-ride-europe` only by luck of the punctuation, and a slightly different spelling makes a new, unknown id.

Options to discuss:

- **Manual:** keep `games.json` as the list of supported games. Add a game there and redeploy before uploading its rules. The API could reject unknown games with a 400 up front, instead of failing later in the pipeline.
- **API sends a `game_id`:** add an optional `game_id` field to the upload metadata, and check it, or the slugified `game_name`, against `games.json`.
- **Automatic:** move the game list out of the code into something the pipeline can write to, such as a DynamoDB table or an S3 JSON file. A new game then gets registered on its first upload. This touches the model game registry (`config.GAMES`) and `GET /v1/games`, so coordinate the change across both components.

The API also returns `202 processing` without a way to check status later. A status endpoint could read the execution named after the `document_id`.

## Build the Lambda package

Both pipeline Lambdas share one ZIP. Build it before `terraform plan` or `apply`. The deploy workflow does this automatically. From the repository root:

    python data_pipeline/build_lambda.py

This installs `requirements-lambda.txt` for Python 3.12 on arm64, then adds `src/board_game_arbiter_ingest`, `lambda_handlers` and `model/arbiter`. It writes data_pipeline/build/lambda_package.zip, which Git ignores. Terraform stops with a message if the ZIP is missing. `terraform destroy` doesn't need it.

## Run the tests

No AWS access needed. From the repository root:

    pip install -r data_pipeline/requirements-dev.txt
    python -m pytest data_pipeline/tests -v

- `test_processor_handler.py`: the processor on a generated PDF, with S3 faked, plus input checks.
- `test_indexer_handler.py`: the indexer reads only its own chunk file, plus input checks and unknown games.
- `test_ingest_core.py`: metadata checks, text normalizing and chunking.
- `test_pipeline_contract.py`: the handoffs between steps (API to processor to state machine to indexer), including a run through the model indexer with Bedrock and S3 Vectors faked.

## AWS permissions

All of these are defined in Terraform:

- **API role:** `s3:PutObject` on `raw/*` and `states:StartExecution` on the state machine.
- **Processor role:** `s3:GetObject` on `raw/*`, `s3:PutObject` on `extracted/*` and `chunks/*`, and CloudWatch Logs.
- **Indexer role:** list and read `chunks/*`, `bedrock:InvokeModel` on Titan Embed v2, `s3vectors:PutVectors` on the rules index, and CloudWatch Logs.
- **State machine role:** `lambda:InvokeFunction` on the two pipeline Lambdas, plus CloudWatch log delivery.
