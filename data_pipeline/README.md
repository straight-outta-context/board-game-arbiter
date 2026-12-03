# Data ingestion

The data bucket is defined in infra/modules/app/data_ingestion.tf, alongside the model storage in model.tf. This contribution owns the S3 bucket and its storage settings. The dev and prod stacks use readable defaults board-game-arbiter-data-dev and board-game-arbiter-data-prod. To handle an S3 global-name collision, set the root Terraform variable data_bucket_name in that environment's tfvars.

The bucket holds originals and generated artifacts directly under `raw/`, `extracted/`, and `chunks/`. The API uploads each original to `raw/` and starts the processing workflow. The processor reads from `raw/` and writes extracted text and chunk JSONL to the other two prefixes.

The platform engineer owns the processor Lambda and Step Functions resources, IAM roles and permissions, and deployment wiring. This contribution provides the bucket, processor handler, and package builder; `infra/modules/app/data_ingestion.tf` does not create compute or IAM resources. The processor Lambda and state machine still need to be added to the shared deployment.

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

Indexing is a separate step today. The processor/state-machine prototype only runs the processor Lambda; the shared Terraform in this branch does not yet define a state machine or an S3 event trigger for indexing. To make newly processed chunks searchable, run the existing indexer manually from the `model/` directory after processing:

    python -m pip install -r requirements.txt
    python -m arbiter.index s3://<bucket>/chunks/

The indexing identity needs access to list and read objects under the data bucket's `chunks/` prefix, invoke the Titan Embed v2 model in Bedrock, and write vectors to the environment's S3 Vectors index. If indexing should happen automatically, the platform deployment must add an indexer task after the processor in Step Functions (or deploy an S3-triggered indexer) and provide those permissions. The API should not call the command directly from `StartExecution`; it starts the workflow, whose deployed states perform the processing and any automated indexing.

The API currently defines a document-upload route, but this integration requires that handler to upload the raw file and start the state machine. The state machine ARN and bucket name should be passed to the API deployment as configuration/outputs; they should not be hard-coded in the handler. For browser uploads using presigned URLs, configure `data_bucket_cors_allowed_origins` with the deployed web app origin. Server-to-server uploads from the API do not need bucket CORS.

## Build the processor package

From the repository root:

    python -m pip install -r data_pipeline/requirements-lambda.txt
    python data_pipeline/build_lambda.py

This creates data_pipeline/build/lambda_package.zip, which is ignored by Git.

## AWS permissions for the platform engineer

Grant the API service role:

- s3:PutObject on the environment bucket's raw/* prefix.
- states:StartExecution on the data-ingestion state machine, if the API starts processing after upload.

Grant the processor Lambda role:

- s3:GetObject on raw/*.
- s3:PutObject on extracted/* and chunks/*.
- CloudWatch Logs permissions, such as AWSLambdaBasicExecutionRole.

Grant the Step Functions execution role:

- lambda:InvokeFunction on the processor Lambda.

The bucket Terraform does not create the API, processor Lambda, state machine, IAM roles, vector index, or deployment workflows.
