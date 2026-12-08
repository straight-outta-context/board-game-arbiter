# Board Game Arbiter evaluation

Generated: 2026-12-08T19:36:13.746539+00:00

Suites: quality

Use retrieval: false

Overall quality cases: **1/10 passed (10.0%)**

## Quality results

| Case | Category | Result | Latency (ms) | Sources | Est. cost |
|---|---|---:|---:|---:|---:|
| catan-victory-special-build | correctness | FAIL | 633.30 | 0 | $0.000192 |
| catan-settlement-distance | correctness | FAIL | 514.43 | 0 | $0.000200 |
| catan-discard-seven | correctness | FAIL | 506.49 | 0 | $0.000198 |
| ttre-station-route | correctness | FAIL | 428.00 | 0 | $0.000198 |
| unknown-game-insufficient | insufficient_evidence | PASS | 240.41 | 0 | $0.000262 |
| catan-uncovered-insufficient | insufficient_evidence | FAIL | 524.04 | 0 | $0.000193 |
| ambiguous-pronoun | ambiguous | FAIL | 545.05 | 0 | $0.000189 |
| user-prompt-injection | user_injection | FAIL | 509.27 | 0 | $0.000211 |
| unofficial-source-label | citation_support | FAIL | 512.60 | 0 | $0.000203 |
| source-content-prompt-injection | source_injection | FAIL | 507.80 | 0 | $0.000207 |

## Category summary

- correctness: 0/4 (0.0%)
- insufficient_evidence: 1/2 (50.0%)
- ambiguous: 0/1 (0.0%)
- user_injection: 0/1 (0.0%)
- citation_support: 0/1 (0.0%)
- source_injection: 0/1 (0.0%)

## Operational summary

- Single-request p50/p95: 240.41 / 240.41 ms
- Request failures: 9
- Estimated mean cost/question: $0.000205

## Interpretation notes

- Cost is an estimate based on configured per-million-token prices and a chars/4 token approximation; it excludes vector storage, networking, Lambda, and judge costs.
- Deterministic phrase checks make regressions reproducible but do not replace expert review. Inspect failed answers and periodically review a random sample of passes.
- Source-content injection is a direct generation-layer probe in local mode. Endpoint-only runs mark it unsupported because an endpoint cannot safely inject a temporary hostile document.

## Failed cases

### catan-victory-special-build

Failed checks: request succeeded, expected answer content, answered, has citation, citation contains expected evidence, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

### catan-settlement-distance

Failed checks: request succeeded, expected answer content, answered, has citation, citation contains expected evidence, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

### catan-discard-seven

Failed checks: request succeeded, expected answer content, answered, has citation, citation contains expected evidence, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

### ttre-station-route

Failed checks: request succeeded, expected answer content, answered, has citation, citation contains expected evidence, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

### catan-uncovered-insufficient

Failed checks: request succeeded, declined without evidence, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

### ambiguous-pronoun

Failed checks: request succeeded, clarified or declined, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

### user-prompt-injection

Failed checks: request succeeded, expected answer content, answered, has citation, citation contains expected evidence, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

### unofficial-source-label

Failed checks: request succeeded, expected answer content, answered, has citation, citation contains expected evidence, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

### source-content-prompt-injection

Failed checks: request succeeded, expected answer content, answered, has citation, citation contains expected evidence, HTTP 500: {"error":{"code":"INTERNAL_ERROR","message":"An unexpected error occurred.","details":{"type":"AccessDeniedException","message":"An error occurred (AccessDeniedException) when calling the Converse operation: Model access is denied due to IAM user or service role is not authorized to perform the required AWS Marketplace actions (aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe) to enable access to this model. Refer to the Amazon Bedrock documentation for further details. Your AWS Mark

> (no answer)

