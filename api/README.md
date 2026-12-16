# API

`openapi.yaml` is the API contract. Its routes are in `paths/`, and the schemas and responses they share are in `components/`. `gateway/src/` holds the Lambda handlers behind API Gateway. They support Python 3.11 or newer and use the API Gateway HTTP API payload v2 event format.

`infra/modules/app/api/` deploys each route as its own Lambda, with these handlers:

- `handlers.chat.lambda_handler` — `POST /v1/chat`
- `handlers.games.lambda_handler` — `GET /v1/games`
- `handlers.documents.lambda_handler` — `POST /v1/documents`, which returns a five-minute presigned URL for the existing data bucket's `raw/` prefix
- `handlers.document_ingestion.lambda_handler` — `POST /v1/documents/{document_id}/ingestion`, which verifies the uploaded object and starts the existing ingestion state machine
- `handlers.document_status.lambda_handler` — `GET /v1/documents/{document_id}`

`app.lambda_handler` dispatches on the event's `routeKey`, so all routes can also point to one Lambda. The handlers import the model's `arbiter` package, which Terraform bundles with them, and boto3, which comes from the Lambda runtime.

## Run the tests

No AWS access needed. From the repository root:

```
python -m pip install -r api/gateway/requirements-dev.txt
python -m pytest api/gateway/tests
```

The contract tests load `api/components/schemas.yaml` and validate handler request and
response payloads against the OpenAPI schemas, so type drift fails the test suite.
