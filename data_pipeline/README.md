# Data ingestion

The data bucket is defined in infra/modules/app/data_pipeline.tf, along with the rest of the pipeline. This contribution owns the S3 bucket and its storage settings. The dev and prod stacks use readable defaults board-game-arbiter-data-dev and board-game-arbiter-data-prod. To handle an S3 global-name collision, set the root Terraform variable data_bucket_name in that environment's tfvars.

The bucket holds originals and generated artifacts directly under `raw/`, `extracted/`, and `chunks/`. The browser uploads each original directly to `raw/` with a presigned URL from the API, then the API starts the processing workflow. The processor reads from `raw/` and writes extracted text and chunk JSONL to the other two prefixes.

The processor Lambda, indexer Lambda, FIFO indexing queue, dead-letter queue and state machine are in `infra/modules/app/data_pipeline.tf`. Each upload runs:

    POST /v1/documents -> presigned PUT to raw/<id>.<ext> -> POST /v1/documents/<id>/ingestion -> StartExecution on bga-<env>-ingestion
      1. ProcessDocument (processor Lambda): raw/<id>.<ext> -> extracted/<id>.jsonl, chunks/<id>.jsonl
      2. IndexChunks (Step Functions callback task): puts a job on the FIFO queue and waits for the indexer Lambda to report completion.
      3. Indexer Lambda: chunks/<id>.jsonl -> S3 Vectors index, via model/arbiter/index.py

The processor step retries Lambda service errors three times. The `IndexChunks` callback task waits while jobs are processed in order by one FIFO message group; the indexer reports success or failure to the waiting execution. If embedding retries are exhausted or indexing otherwise fails, that execution ends in `IngestionFailed`, with the error and cause visible in the Step Functions console. The execution is named after the `document_id`. Queue messages that fail delivery repeatedly move to the indexing dead-letter queue.

The FIFO message group serializes indexing jobs without setting reserved Lambda concurrency, so the worker does not require an account concurrency quota increase. Within an indexing run, Bedrock throttling and temporary service errors are retried with backoff by the model embedding code; if those retries are exhausted, the waiting workflow fails and the job can be rerun.

Uploads can be PDF, plain text (.txt), or HTML (.html or .htm) files. The processor accepts unencrypted PDFs and PDFs that can be opened with a blank password. PDFs requiring a non-empty password still fail with a clear error. The Lambda package installs pypdf's `crypto` extra for encrypted PDF support.

## Connect the API to the processor

The API and browser perform these steps before the processor runs:

1. `POST /v1/documents` generates a `document_id` and a five-minute presigned S3 PUT URL for the bucket exported as `data_bucket_name`, using a key under `raw/`, such as `raw/<document_id>.pdf`.
2. The browser uses that URL to upload the original directly into the same data bucket.
3. `POST /v1/documents/<document_id>/ingestion` verifies that the object exists, then calls `StartExecution` on the deployed ingestion state machine with the bucket name, raw object key, document ID, and normalized metadata in the JSON input below.
4. The state machine passes its input unchanged to `lambda_handlers.processor_handler.lambda_handler`; the existing processor, queue, and indexer steps are unchanged.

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

The `IndexChunks` step enqueues each document and waits for the queue-triggered `lambda_handlers/indexer_handler.py` to call the model's `arbiter.index.index_chunks` on that document's chunk file. This is the same code behind `python -m arbiter.index`. Re-indexing by hand still works from the `model/` folder:

    python -m pip install -r requirements.txt
    python -m arbiter.index s3://<bucket>/chunks/

### Unknown games

The indexer stops on any chunk whose `game_id` is not in `model/arbiter/games.json` (today: `catan`, `ticket-to-ride-europe`, `warhammer`). The upload still lands in `raw/` and gets chunked, but the run fails at `IndexChunks`, so the document never becomes searchable.

The API doesn't accept a `game_id` yet. It builds one by slugifying `game_name` (see `_slug` in `api/gateway/src/handlers/document_ingestion.py`). That works for simple names like "Catan", but "Ticket to Ride: Europe" becomes `ticket-to-ride-europe` only by luck of the punctuation, and a slightly different spelling makes a new, unknown id.

Options to discuss:

- **Manual:** keep `games.json` as the list of supported games. Add a game there and redeploy before uploading its rules. The API could reject unknown games with a 400 up front, instead of failing later in the pipeline.
- **API sends a `game_id`:** add an optional `game_id` field to the upload metadata, and check it, or the slugified `game_name`, against `games.json`.
- **Automatic:** move the game list out of the code into something the pipeline can write to, such as a DynamoDB table or an S3 JSON file. A new game then gets registered on its first upload. This touches the model game registry (`config.GAMES`) and `GET /v1/games`, so coordinate the change across both components.

The frontend checks the execution named after the `document_id` through `GET /v1/documents/<document_id>` until it finishes.

## Monthly BoardGameGeek metadata sync

When an approved BoardGameGeek (BGG) XML API token is configured, an EventBridge schedule invokes a small Lambda on the first day of each month at 08:00 UTC. It fetches BGG XML API2 metadata for Catan (BGG ID 13) and Ticket to Ride: Europe (BGG ID 9209), converts selected fields to HTML, and writes the HTML under `raw/`. It records a content hash in `bgg-state/` and skips unchanged games. Changed documents start the same ingestion state machine used for uploaded rulebooks; the processor, FIFO indexer queue, and vector index remain shared.

The metadata includes descriptive game details and is marked `authority: unofficial`, `source_type: external_game_metadata`, with a BGG citation URL. It is supplementary context; official rulebook material remains authoritative for rules. Requests are made server-side with a delay between games and retries for temporary throttling and service errors. BGG application registration and authorization are required. Store the token as a Secrets Manager secret and pass its ARN as `bgg_api_token_secret_arn` in the dev or prod Terraform environment to enable the schedule. When the ARN is unset, no BGG Lambda or schedule is created. See the [BGG API usage policy](https://boardgamegeek.com/using_the_xml_api) for the current license and usage rules.

The token secret must already exist in the target AWS account and region before Terraform apply. For GitHub deployments, configure the repository Environment variable `BGG_API_TOKEN_SECRET_ARN` in the matching `dev` or `prod` environment; the deploy workflow passes it to Terraform as `bgg_api_token_secret_arn`. The value is the ARN, not the token. For local Terraform applies, add the ARN to that environment's ignored `terraform.tfvars` file, for example `bgg_api_token_secret_arn = "arn:aws:secretsmanager:us-east-1:123456789012:secret:bgg-api-token-AbCdEf"`. The Terraform deploy role needs permission to create or update the Lambda, EventBridge, and IAM resources. The sync Lambda role can read the configured secret, read and write its raw HTML and `bgg-state/` objects, list the bucket only for the `bgg-state/` prefix to check whether prior state exists, and start or inspect its ingestion executions. The token itself stays in Secrets Manager and is not a Terraform value. To add or remove games, update `GAMES` in `data_pipeline/lambda_handlers/bgg_sync_handler.py` using the game's existing ID from `model/arbiter/games.json`.

The first monthly run after enabling the schedule is the first fetch. For an immediate initial sync, invoke the `bga-<env>-ingestion-bgg-sync` Lambda once from the AWS console or CLI. Each changed game starts an ordinary ingestion execution, so inspect the existing Step Functions workflow and indexing dead-letter queue for failures.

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

- **API role:** `s3:PutObject` and `s3:GetObject` on `raw/*`, plus `states:StartExecution` on the state machine. `PutObject` signs the browser's direct upload, and `GetObject` permits the ingestion route's object metadata check.
- **Processor role:** `s3:GetObject` on `raw/*`, `s3:PutObject` on `extracted/*` and `chunks/*`, and CloudWatch Logs.
- **Indexer role:** receive and delete messages from the indexing queue, list and read `chunks/*`, call Titan Embed v2 and write vectors, and call `states:SendTaskSuccess` or `states:SendTaskFailure` to resume the waiting workflow.
- **State machine role:** `lambda:InvokeFunction` on the processor Lambda and `sqs:SendMessage` on the indexing queue, plus CloudWatch log delivery.
