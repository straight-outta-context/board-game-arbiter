# API Gateway Lambda handlers

The source supports Python 3.11 or newer, uses the API Gateway HTTP API payload v2
event format, and has no runtime dependencies outside the Python standard library.

Each route can be deployed as its own Lambda using these handler values (with `src`
as the deployment package root):

- `handlers.chat.lambda_handler` — `POST /v1/chat`
- `handlers.games.lambda_handler` — `GET /v1/games`
- `handlers.documents.lambda_handler` — `POST /v1/documents`

Alternatively, all routes can point to `app.lambda_handler`, which dispatches on the
event's `routeKey`. Terraform and service integrations are intentionally not included.

Install the development dependencies and run the tests from this directory:

```text
python -m pip install -r requirements-dev.txt
python -m pytest
```

The contract tests load `../components/schemas.yaml` and validate handler request and
response payloads against the OpenAPI schemas, so type drift fails the test suite.

