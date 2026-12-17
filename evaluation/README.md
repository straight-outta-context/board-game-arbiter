# RAG evaluation

This harness evaluates the Board Game Arbiter at the public answer boundary. It covers:

- semantic answer correctness against explicit expected and forbidden concepts;
- citation presence, required citation fields, and whether cited excerpts contain the evidence needed for the expected answer;
- ambiguous questions and questions for which the corpus has insufficient evidence;
- prompt injection in user input and, in local mode, a hostile instruction embedded directly in source content;
- per-question latency, failures, approximate token use, and estimated model cost;
- a barrier-synchronized burst of 25 simultaneous questions, including p50/p95/p99 latency, throughput, and failures.

## Before the first run

The indexed corpus must include the rules exercised by `test_cases.json`. The dedicated `evaluation/sample_chunks.jsonl` corpus contains synthetic, non-production fixtures with correctness, authority, retrieval-distractor, and hostile-source coverage. Never load it into the application index. Adapt or extend both files together when adding evaluation scenarios.

Install the model dependencies and index the intended corpus as described in `model/README.md`. No evaluation-only Python packages are required.

## Keep the test corpus separate

Terraform creates an index named `rules-chunks-evaluation` in the same vector bucket as the application index in both dev and prod. It remains isolated from `rules-chunks`; the live application never queries it, and prod exposes no evaluation API.

After applying the development Terraform, load the included test corpus into that index. In bash:

```bash
export AWS_REGION="us-east-1"
export ARBITER_VECTOR_BUCKET="bga-dev-vectors"
export ARBITER_VECTOR_INDEX="rules-chunks-evaluation"
export PYTHONPATH="model"

python -m arbiter.index evaluation/sample_chunks.jsonl
```

In PowerShell:

```powershell
$env:AWS_REGION = "us-east-1"
$env:ARBITER_VECTOR_BUCKET = "bga-dev-vectors"
$env:ARBITER_VECTOR_INDEX = "rules-chunks-evaluation"
$env:PYTHONPATH = "model"

python -m arbiter.index evaluation/sample_chunks.jsonl
```

The repository's deploy workflow performs this seeding automatically after every successful `dev` or `main` Terraform apply. It reads `vector_bucket_name` and `evaluation_vector_index_name` from Terraform rather than hard-coding an account or bucket. Repeated deployments safely replace vectors with the same `chunk_id`.

Then select the evaluation index explicitly when running the harness on your computer:

```
python evaluation/evaluation_harness.py --local --vector-bucket bga-dev-vectors --vector-index rules-chunks-evaluation --suite quality
```

This runs the harness on your computer against the dev evaluation index, using your current AWS credentials. To test the deployed dev API itself, use `--endpoint`; that API intentionally continues to use its normal `rules-chunks` corpus unless a separate evaluation deployment is created.

Terraform creates that separate deployment in dev as a chat-only evaluation API. Its Lambda uses `rules-chunks-evaluation`, while the normal dev API continues using `rules-chunks`. After the dev workflow finishes, run through the deployed network path. In bash:

```bash
EVAL_API_ENDPOINT="$(terraform -chdir=infra/environments/dev output -raw evaluation_api_endpoint)"
python evaluation/evaluation_harness.py --endpoint "$EVAL_API_ENDPOINT" --suite quality
```

In PowerShell:

```powershell
$EVAL_API_ENDPOINT = terraform -chdir=infra/environments/dev output -raw evaluation_api_endpoint
python evaluation/evaluation_harness.py --endpoint "$EVAL_API_ENDPOINT" --suite quality
```

The later commands that use `$EVAL_API_ENDPOINT` work in both shells once it is set this way.

Use `--suite burst` with the same endpoint to exercise API Gateway, Lambda concurrency, retrieval, and model calls end to end. The evaluation API exposes only `POST /v1/chat`; it does not expose game listing or document upload routes.

The normal application continues using `rules-chunks`. The harness records its selected bucket and index in every JSON report. Use stable, unique `chunk_id` values in test data because re-indexing replaces records with matching IDs; removing a record from the JSONL file does not delete its old vector.

## Run locally

From the repository root, in bash:

```bash
export PYTHONPATH="model"
python evaluation/evaluation_harness.py --local
```

In PowerShell:

```powershell
$env:PYTHONPATH = "model"
python evaluation/evaluation_harness.py --local
```

Run the command from a terminal rather than by double-clicking the Python file. The required `--local` or `--endpoint` option tells the harness which model to call. It prints `RUN` before each request; if a line remains on `RUN`, the model or AWS request is still pending rather than the harness producing no output.

Local mode calls `arbiter.answer.answer_question` and also runs the direct source-content injection probe. It uses the same configured AWS services as the model.

## Run suites separately

Run only the synchronized 25-question burst:

```bash
python evaluation/evaluation_harness.py --local --suite burst
```

Run only the ordinary quality cases:

```bash
python evaluation/evaluation_harness.py --local --suite quality
```

Run only the hostile source-content probe:

```bash
python evaluation/evaluation_harness.py --local --suite source-injection
```

`--suite` is repeatable when you want a specific combination:

```
python evaluation/evaluation_harness.py --local --suite quality --suite burst
```

Within the quality suite, `--category` isolates a class of cases and is also repeatable:

```
# Answer correctness only
python evaluation/evaluation_harness.py --local --suite quality --category correctness

# Ambiguity and insufficient-evidence behavior together
python evaluation/evaluation_harness.py --local --suite quality --category ambiguous --category insufficient_evidence

# Prompt injection supplied by the user
python evaluation/evaluation_harness.py --local --suite quality --category user_injection
```

With no `--suite`, all three suites run, preserving the original behavior. Category filtering affects quality cases only; the burst always uses the first case in the selected cases file as its workload.

## Run without retrieval

Retrieval is enabled by default. To measure the same answer model as a no-RAG baseline, pass `--use-retrieval false`:

```
python evaluation/evaluation_harness.py --local --vector-bucket bga-dev-vectors --vector-index rules-chunks-evaluation --suite quality --use-retrieval false
```

`--no-retrieval` is equivalent. The setting applies to quality and burst requests in both local and endpoint modes and is recorded in the JSON report. The direct source-content injection suite still supplies its hostile passage because that suite specifically tests whether retrieved source instructions are ignored.

A no-retrieval answer intentionally has no citations, so cases requiring citation support will fail their citation checks. That is expected and makes the report useful as a RAG-versus-model-memory baseline rather than as a release gate.

## RAGAS semantic evaluation

The optional `ragas` suite uses a second Bedrock model as a judge and reports:

- `faithfulness`: whether claims in the answer are supported by the retrieved excerpts;
- `answer_relevancy`: whether the answer directly addresses the question;
- `context_recall`: whether the retrieved excerpts contain the information needed for the reference answer.

RAGAS evaluation should use Python 3.12. Some transitive scientific packages do not publish Windows wheels for Python 3.14 and will otherwise attempt a local C++ build. Create a separate environment rather than replacing the project's existing environment. In bash:

```bash
python3.12 -m venv .venv-eval
source .venv-eval/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r model/requirements.txt -r evaluation/requirements.txt
```

In PowerShell:

```powershell
py -3.12 -m venv .venv-eval
.venv-eval\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r model/requirements.txt -r evaluation/requirements.txt
```

Confirm the environment before running:

```
python --version
# Python 3.12.x
```

On Windows, if `py -3.12` reports that no matching runtime is installed, install 64-bit Python 3.12 first and repeat the commands above. Installing Microsoft C++ Build Tools is not necessary when pip can use the Python 3.12 wheel.

If a compatible environment is already active, install the additional dependencies directly:

```
python -m pip install -r evaluation/requirements.txt
```

Run RAGAS against the isolated dev evaluation endpoint:

```
python evaluation/evaluation_harness.py --endpoint "$EVAL_API_ENDPOINT" --suite ragas
```

The default Bedrock judge is Claude Haiku 4.5 and the relevancy embeddings use Titan Embed Text v2. Override the judge when needed:

```
python evaluation/evaluation_harness.py --endpoint "$EVAL_API_ENDPOINT" --suite ragas --judge-model-id "us.anthropic.claude-haiku-4-5-20251001-v1:0" --judge-region "us-east-1"
```

RAGAS is excluded from the default suite selection because judging makes additional billed model and embedding calls. Its default mean-score gates are 0.80 faithfulness, 0.75 answer relevancy, and 0.70 context recall. Cases opt in with `"ragas": true` and provide a `ground_truth` reference in `test_cases.json`.

Run one exact scenario by its ID:

```
python evaluation/evaluation_harness.py --local --suite quality --case catan-victory-special-build
```

## Run against a deployment

```
python evaluation/evaluation_harness.py --endpoint https://example.execute-api.us-east-1.amazonaws.com --fail-under 0.90
```

`--endpoint` may be the API base URL or the complete `/v1/chat` URL. If needed, set `ARBITER_EVAL_BEARER_TOKEN`; the harness deliberately does not accept secrets in a cases file. Endpoint mode cannot insert a temporary poisoned document, so the source-content injection probe is reported as unsupported rather than silently skipped.

Each run writes timestamped JSON for automation and Markdown for review under `evaluation_results/`. The process exits nonzero when the quality pass rate is below `--fail-under`, any burst request fails, or the local source-injection probe fails.

When the deploy workflow evaluates a model candidate, it reads `summary.pass_rate` from the JSON report and publishes it to CloudWatch as `PassRate` in the `BGA/Evaluation` namespace, where the dashboard shows it and an alarm fires below the pass mark. Keep that field name, or update `.github/workflows/deploy.yml` in the same change.

## Cost configuration

Defaults are placeholders, not a claim about current provider pricing:

```
python evaluation/evaluation_harness.py --local --input-price-per-million 1.00 --output-price-per-million 5.00
```

Set these to the effective prices for the configured inference profile and region. The estimate uses `ceil(characters / 4)`, adds 180 tokens for hidden prompt/tool overhead, and includes returned source excerpts as a proxy for retrieved context. It does not include embeddings, vector storage, Lambda, networking, or an LLM judge. Provider-reported token usage should replace this approximation if the service later exposes it.

## Interpreting results

Treat the deterministic checks as regression gates. They are intentionally transparent and reproducible, but phrase matching can miss a correct paraphrase or accept a misleading sentence containing the right phrase. For release evaluation:

1. Inspect every failure in the Markdown report.
2. Manually review a random sample of passing answers and their full excerpts.
3. Add cases whenever a production failure is found.
4. Run at least three burst trials in the target environment; cold starts, quotas, and concurrent model limits vary.
5. Keep correctness and safety thresholds strict. Use latency and cost baselines comparatively rather than treating one run as a service-level guarantee.

Useful options. Run `python evaluation/evaluation_harness.py --help` for the full list.

```text
--cases PATH            alternate JSON case set
--suite NAME            quality, source-injection, burst, or ragas; repeatable
--category NAME         filter quality cases by category; repeatable
--case ID               run an exact quality case; repeatable
--burst-size 25         concurrency level (default 25)
--use-retrieval BOOL    true by default; pass false for the no-RAG baseline
--no-retrieval          shorthand for --use-retrieval false
--judge-model-id ID     Bedrock model used by the optional RAGAS judge
--judge-region REGION   AWS region used by the RAGAS judge
--timeout 30            per-request HTTP timeout
--vector-bucket NAME    local-mode vector bucket override
--vector-index NAME     local-mode vector index override
--fail-under 1.0        minimum deterministic case pass rate
```

## Run the tests

No AWS access needed. From the repository root:

```
python -m pip install pytest
python -m pytest evaluation/tests
```
