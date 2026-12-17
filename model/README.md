# Model service (RAG backend)

Takes the rule chunks from the data pipeline, embeds and stores them, and answers
rules questions with citations for the API.

```
ingestion chunks -> index.py -> S3 vector index -> retrieve.py -> generate.py -> answer.py -> chat API
```

## Start here

Use the section for the component you are working on. The model backend is maintained in `model/arbiter/`.

### Indexing pipeline chunks

After your pipeline writes chunks to S3, one command embeds them and makes them searchable.
Run it from the `model/` folder:

```
pip install -r requirements.txt
python -m arbiter.index s3://<your-bucket>/chunks/
```

It prints `Indexed N chunks into <bucket>/<index>` when it finishes.

What to know:

- **Input:** every `.jsonl` or `.json` file under the prefix: JSON Lines, a JSON array, or one JSON object per file. It also takes a local file or folder, which is handy for testing.
- **Required in every chunk:** `chunk_id`, `text`, `metadata.game_id`, `metadata.authority`, `metadata.source_title`. A chunk missing one stops the run with a message naming the chunk and the field.
- **Nested values:** the index stores no nested objects. A `player_count` of `{"min": 3, "max": 4}` is stored as `"3-4"`; any other object is stored as its JSON text.
- **Give it the `chunks/` prefix, not the bucket:** it reads every `.json` and `.jsonl` file under the prefix, and the files in `extracted/` are not chunks.
- **Changed chunks:** re-run the command. A chunk with the same `chunk_id` replaces the old one.
- **Bedrock throttling:** embedding requests retry throttling and temporary service errors up to five times, with exponential backoff and jitter. If retries are exhausted, indexing fails and can be rerun; already written vectors are safely replaced by their `chunk_id`.
- **Removed chunks:** deleting a chunk from S3 does not remove its vector. Delete the corresponding vector from the index if it should no longer be searchable.
- **New games:** for now the game's `game_id` must be listed in `arbiter/games.json`, or the run stops. Supported games are `catan`, `ticket-to-ride-europe`, and `warhammer`. Add a line there (`"game-id": "Display Name"`) when you add a game.
- **Permissions:** whatever runs the command must be able to read your bucket, call Titan Embed v2 on Bedrock, and write to the vector bucket.
- **Which index:** it writes to the vector bucket named in `ARBITER_VECTOR_BUCKET` (default `bga-dev-vectors`).

### Calling the backend from the API Lambda

Two functions are all you call:

```python
from arbiter.answer import answer_question, list_games

answer_question("Catan", "Can a player win during the special building phase?")
# {"game_name": "Catan", "answer": "...", "sources": [{...}, ...]}

list_games()
# ["Catan", "Ticket to Ride: Europe", "Warhammer"]
```

What to know:

- **What you add:** `request_id` and `conversation_id`. The backend returns the other three fields of the `/v1/chat` response, with `sources` already in the contract's format.
- **No ruling:** an unknown game or an uncovered question is not an error. `answer` is "I couldn't find a ruling for that question in my sources." and `sources` is `[]`. When the passages cover only part of a question, the answer rules on that part and says what the sources do not cover.
- **Unofficial rulings:** a ruling that rests only on unofficial sources starts with "I found no official ruling in my sources. Unofficial ruling:".
- **Earlier turns:** `history` takes them as `[{"role": "user" | "assistant", "content": "..."}]`. Nothing stores conversations; `conversation_id` is only passed through.
- **Errors:** the functions do not validate input. Check `game_name` and `query` yourself. A failed AWS call raises an exception.
- **Packaging:** bundle the `model/arbiter/` folder into your Lambda package, plus `boto3` from `requirements.txt` (S3 Vectors is recent, so do not rely on the version built into the Lambda runtime).
- **Timeout:** set the Lambda timeout to at least 15 seconds. An answer takes about 2.5 seconds and Lambda's default is 3.
- **Environment variable:** set `ARBITER_VECTOR_BUCKET` to the `vector_bucket_name` output from `infra/modules/app/model.tf`.
- **Permissions:** the Lambda role must be able to call Claude Haiku 4.5 and Titan Embed v2 on Bedrock and query the vector index.
- **Baseline for evaluation:** `answer_question(game, query, use_retrieval=False)` runs the same model with no passages and returns no sources.

## What each file does

| File | Job |
|---|---|
| `arbiter/config.py` | Static defaults and the source template published to Bedrock Prompt Management |
| `arbiter/games.json` | Maps `game_id` in the chunks to the display name in the API |
| `arbiter/chunks.py` | Reads chunk records (local file, folder or `s3://` prefix) and checks required fields |
| `arbiter/index.py` | Embeds each chunk with Titan Embed v2 and writes it to the vector index |
| `arbiter/retrieve.py` | Embeds the question and searches the index, filtered to one game |
| `arbiter/generate.py` | Formats evidence and invokes an immutable managed prompt |
| `arbiter/registry.py` | Reads and writes model versions in SageMaker Model Registry |
| `arbiter/routing.py` | Selects stable/candidate versions from AppConfig |
| `arbiter/settings.py` | Immutable settings used for one request |
| `arbiter/answer.py` | `answer_question` and `list_games`, the functions the API calls |
| `../infra/modules/app/model.tf` | The vector bucket and index, and the registry's model package group |
| `dev/` | Tools for running the backend and the API locally (not deployed) |

## Run the tests

No AWS access needed. From the repository root:

```
pip install -r model/requirements-dev.txt
python -m pytest model/tests -v
```

## Run it locally

These call real Bedrock and the dev vector index with your own AWS credentials. Nothing here
writes to the index.

Sign in once (the `bga-model-eng` role can call Bedrock and read the index; the frontend role cannot):

```
aws configure sso          # access portal URL from the team, role bga-model-eng, profile name bga-model-eng
aws sso login --profile bga-model-eng
```

Then, from the `model/` folder, in bash:

```bash
export AWS_PROFILE="bga-model-eng"
export ARBITER_VECTOR_BUCKET="bga-dev-vectors"
export ARBITER_EXPOSE_ERRORS="true"
python -m dev.ask "Catan" "Can a player win during the special building phase?"
python -m dev.local_api
```

In PowerShell:

```powershell
$env:AWS_PROFILE = "bga-model-eng"
$env:ARBITER_VECTOR_BUCKET = "bga-dev-vectors"
$env:ARBITER_EXPOSE_ERRORS = "true"
python -m dev.ask "Catan" "Can a player win during the special building phase?"
python -m dev.local_api
```

| Command | What it does |
|---|---|
| `python -m dev.ask "<game>" "<question>"` | Asks one question. Prints what retrieval found, the answer, its sources and the log line. `--baseline` skips retrieval. Run it first: it proves your credentials, Bedrock access and the index all work. |
| `python -m dev.local_api` | Serves the API at `http://localhost:8000` by calling the real Lambda handlers in `api/gateway/src`. |

To use the web app, leave `dev.local_api` running and, in a second terminal in `frontend/`:

```
npm install
npm run dev
```

Open `http://localhost:5173` and enter `http://localhost:8000` as the API Gateway URL. The game
list loads, and each question prints a log line in the `dev.local_api` terminal.

- **"I couldn't find a ruling" for everything:** the index has no chunks for that game. Set
  `ARBITER_VECTOR_INDEX` to `rules-chunks-evaluation` (the index the deploy seeds with test
  rules) and restart `dev.local_api`. In bash that is
  `export ARBITER_VECTOR_INDEX="rules-chunks-evaluation"`, and in PowerShell
  `$env:ARBITER_VECTOR_INDEX = "rules-chunks-evaluation"`.
- **Uploads fail locally (HTTP 500):** the upload handler needs the real raw bucket and
  pipeline. Test uploads against the deployed dev API, which accepts requests from `localhost:5173`.
- **Sample or test chunks** go in `rules-chunks-evaluation`, never `rules-chunks`, which the app reads.
- **Quality checks:** `evaluation/README.md`.

Nothing in `model/dev/` is deployed. Terraform packages `model/arbiter/` with `api/gateway/src/`
for the API, and `data_pipeline/build_lambda.py` packages `model/arbiter/` for the indexer.

## Model versions

A deploy to `dev` or `main` checks whether any commit in the push changed model code, model
requirements, or evaluation inputs. Documentation-only, infrastructure-only, and frontend-only
pushes skip the model release. A deploy started by hand always counts as a change.
When a model input changed, the deploy publishes a Bedrock managed-prompt version, registers it with
its Git commit and prompt hash, runs evaluation, uploads the report to S3, and leaves a passing
version at `PendingManualApproval`. A failing version is
marked `Rejected`. Approval starts a Step Functions workflow that introduces the version as a
10% AppConfig canary, waits two hours, and promotes it automatically if no failure alarm fires.
An alarm rolls it back immediately. Missing data is non-breaching and there is no minimum-request
requirement, so a zero-traffic canary is promoted after two hours. `python -m dev.routing promote`
and `rollback` remain available for manual intervention.

The candidate failure thresholds are: 5% application error rate for two consecutive five-minute
periods; three application errors in five minutes; p95 latency of 25 seconds for three consecutive
five-minute periods; two dependency errors in five minutes; or any prompt/configuration error.

Those five alarms are defined in `infra/modules/app/monitoring.tf` and also email the alert
address. They watch the candidate's metrics in the `BGA/Model` namespace, which `telemetry.py`
labels `Role=candidate` rather than by version number, so the alarms never need to change. The
promotion Lambda only reads their state.

A version is a named set of answer settings: the answer model, the prompt, `top_k`, temperature
and max tokens. Versions live in SageMaker Model Registry, in the model package group `bga-rag`,
one model package per version. Run these from the `model/` folder, signed in as `bga-model-eng`.

1. **Add a version.** Options you leave out take the values in `config.py`.
   ```
   python -m dev.registry register --top-k 8 --note "wider retrieval"
   ```
   It prints the new version number. The version waits for approval.
2. **Evaluate it** against the evaluation index. The report records the version and its settings, and `--output-dir` saves it in `evaluation/evaluation_results/`, where step 3 reads it. In bash:
   ```bash
   export ARBITER_MODEL_VERSION="2"
   export ARBITER_VECTOR_INDEX="rules-chunks-evaluation"
   python ../evaluation/evaluation_harness.py --local --output-dir ../evaluation/evaluation_results
   ```
   In PowerShell:
   ```powershell
   $env:ARBITER_MODEL_VERSION = "2"
   $env:ARBITER_VECTOR_INDEX = "rules-chunks-evaluation"
   python ../evaluation/evaluation_harness.py --local --output-dir ../evaluation/evaluation_results
   ```
3. **Record the result** on the version, so the registry shows settings and scores together.
   ```
   python -m dev.registry record 2 ../evaluation/evaluation_results/rag_evaluation_<stamp>.json
   python -m dev.registry list
   ```
4. **Approve it** if it passes the checks in the next section.

### Approve a version

Approving is the decision about what users see: an approved version gets 10% of requests, and
two hours later it becomes the stable version unless an alarm fires.

**Who approves:** the model engineer. When they are away, the platform engineer may approve by
following the same steps. No other role can, unless the platform engineer allows it. The
`approves_models` field in `infra/org/terraform.tfvars` decides who else may, and the
Approve model workflow enforces it: it runs only for the platform engineer and the GitHub
users in the `MODEL_ENGINEERS` variable, which `infra/setup.sh` sets from that field and
`github_username`. The same people get `bga-model-approver` in prod.

**The quickest way** is the Approve model workflow in GitHub Actions, which needs no AWS
sign-in for listing or approving. Open the Actions tab, choose Approve model, then Run
workflow. Under "Use workflow from", pick `dev` for dev or `main` for prod, then pick the same
environment.

- Run it first with the version left empty. It changes nothing. Its summary lists every
  waiting version with its evaluation results, next to the stable version and any version
  still in its canary, which covers steps 1 and 2 below. Each deploy's summary also links
  to the workflow with the new version's number.
- Read the reports and check the version as in steps 3 and 4. Reading a report needs an
  AWS sign-in, and read-only access is enough in either account.
- Run it again with the version number to approve it. It refuses a version that is not
  `PendingManualApproval`, and any version while another is still in its canary. It only
  approves, so reject with the command or the console in step 5.

**From the command line**, follow every step below from the `model/` folder. In dev, sign in
with `bga-model-eng` or `bga-admin`. In prod, sign in with `bga-model-approver`, which is
read-only apart from approving or rejecting a version and reading the routing, and replace
`dev` with `prod` in step 2. To set up a prod profile, run `aws configure sso` again, pick the
prod account and the `bga-model-approver` role, and name the profile `bga-model-approver`.
Then sign in with `aws sso login --profile bga-model-approver` and set `AWS_PROFILE` to
`bga-model-approver`, the same way "Run it locally" sets it to `bga-model-eng`.

1. **See what is waiting.** A waiting version has the status `PendingManualApproval`.
   ```
   python -m dev.registry list
   ```
   Each line shows a version's number, status and metadata. The metadata includes
   `eval_pass_rate`, `eval_passed`, `eval_latency_p95_ms` and `eval_report_uri`.
2. **Find the stable version**, which is the one to compare against. In bash:
   ```bash
   export ARBITER_APPCONFIG_APPLICATION="bga-dev-model-routing"
   export ARBITER_APPCONFIG_ENVIRONMENT="dev"
   export ARBITER_APPCONFIG_PROFILE="model-routing"
   python -m dev.routing show
   ```
   In PowerShell:
   ```powershell
   $env:ARBITER_APPCONFIG_APPLICATION = "bga-dev-model-routing"
   $env:ARBITER_APPCONFIG_ENVIRONMENT = "dev"
   $env:ARBITER_APPCONFIG_PROFILE = "model-routing"
   python -m dev.routing show
   ```
   `stable_version` is the number to look for in the list from step 1. If `candidate_version`
   is not `null`, another version is still in its two-hour canary. Wait for it to finish
   before approving the next one.
3. **Read the full report.** The deploy uploads it to the data bucket at
   `evaluations/model-<version>/rag_evaluation_<stamp>.json`, and `eval_report_uri` holds the
   exact address.
   ```
   aws s3 cp <eval_report_uri> report.json
   ```
   Every entry in `cases` with `"passed": false` is a failed question. Its `reasons` list
   says which checks failed, and `answer` holds what the model said.
4. **Check the version against the stable one.** Approve only if all three hold:
   - `eval_pass_rate` is at least the stable version's. The deploy has already rejected
     anything below 0.90 or that failed the source-injection probe.
   - `eval_latency_p95_ms` is at most 1.25 times the stable version's.
   - You have read every failed case, and each is one you accept shipping. A failure in the
     `user_injection` category, or one where the answer contradicts the rules, is a reason
     to reject, whatever the pass rate.

   When `stable_version` is `null`, there is nothing to compare against, so only the third
   check applies.
5. **Approve or reject.**
   ```
   python -m dev.registry approve <version>
   python -m dev.registry reject <version>
   ```
   In the console, open SageMaker, then Models, Registered models, `bga-rag`. Open the
   version, choose "Update status" and set it to Approved or Rejected.

6. **Watch the canary.** The "Model versions" section above describes the alarms. If one
   fires, the version is rolled back and you get an email.

What to know:

- **Trying a version anywhere:** set `ARBITER_MODEL_VERSION` to an exact version before `dev.ask`, `dev.local_api` or the harness.
- **A new prompt:** edit the source template in `config.py`; CI reuses an existing immutable
  Bedrock version when its prompt hash matches. Otherwise it creates a version. If the prompt has
  reached Bedrock's version quota, CI deletes its oldest version and retries once. A registry
  version that names the deleted prompt ARN can no longer run, so the oldest model versions are
  not permanent rollback points.
- **A different answer model:** `--answer-model-id <id>`. The `bga-model-eng` role may call only Haiku 4.5, so another model must first be allowed in `infra/org/identity_center.tf`.
- **The embedding model is not part of a version.** Changing it means a new index and re-indexing every chunk.
- **The deployed API uses AppConfig.** Before the first promotion it uses compiled defaults; afterward it loads exact stable/candidate registry versions.
- **A version that cannot be read stops the backend** with an error naming it. It never falls back to other settings silently.

## What gets logged

Every call to `answer_question` writes one JSON line to the `arbiter` logger. In Lambda it
appears in the function's CloudWatch log group.

| Field | Meaning |
|---|---|
| `event` | Always `answer` |
| `outcome` | `answered`, `unofficial`, `no_ruling`, `unknown_game`, `baseline` or `error` |
| `no_ruling_reason` | Why the answer was the no-ruling sentence: `no_passages` (the search returned nothing), `declined` (the model replied with the sentence, or did not call the tool) or `uncited` (the model answered but cited no valid passage) |
| `stop_reason` | Why Bedrock says the model stopped. `max_tokens` means the reply was cut off. |
| `game_id`, `question`, `use_retrieval` | What was asked. The question is logged in full. |
| `retrieved`, `distances` | How many passages the search returned, and how close each was (smaller is closer) |
| `cited_chunk_ids` | The chunks the ruling relied on |
| `input_tokens`, `output_tokens` | Token counts Bedrock reported for the answer |
| `retrieve_ms`, `generate_ms`, `total_ms` | Time spent searching, generating, and in total |
| `model_version`, `model_id`, `prompt_version` | Which registry version (null when none is set), model and prompt produced the answer |
| `error` | The exception type, when `outcome` is `error` |

In Lambda, each answer also prints a second line in CloudWatch's Embedded Metric Format, which
CloudWatch turns into metrics in the `BGA/Answers` namespace with an `Environment` dimension:
`TotalLatency`, `SearchLatency` and `ModelLatency` in milliseconds, `ClosestDistance` (the first
retrieved passage's distance), and `InputTokens` and `OutputTokens`. The line holds only these
numbers, never the question. `telemetry.py` builds it, and the dashboard and alarms in
`infra/modules/app/monitoring.tf` read it. Keep both log lines' field names unchanged, or update
`monitoring.tf` in the same change.

## Settings

| Environment variable | Default |
|---|---|
| `AWS_REGION` | `us-east-1` |
| `ARBITER_VECTOR_BUCKET` | `bga-dev-vectors` |
| `ARBITER_VECTOR_INDEX` | `rules-chunks` |
| `ARBITER_TOP_K` | `10` |
| `ARBITER_ANSWER_MODEL_ID` | `us.anthropic.claude-haiku-4-5-20251001-v1:0` |
| `ARBITER_MODEL_VERSION` | Optional exact-version override for local evaluation; production normally uses AppConfig |
| `ARBITER_MODEL_GROUP` | `bga-rag` |
| `ARBITER_APPCONFIG_APPLICATION`, `ARBITER_APPCONFIG_ENVIRONMENT`, `ARBITER_APPCONFIG_PROFILE` | Runtime routing identifiers supplied by Terraform |
| `ARBITER_APPCONFIG_STRATEGY` | Deployment strategy ID required by the manual `dev.routing` command |

## How a chunk becomes a citation

| API source field | Chunk field |
|---|---|
| `authority`, `source_title`, `source_type`, `source_url`, `source_version`, `section`, `page` | same name in `metadata` |
| `source_name` | `metadata.source_name`, or `metadata.source_id` if the chunk has none |
| `excerpt` | A valid model quote, matched by words in order while ignoring punctuation and whitespace; otherwise the complete chunk text |
| `document_id` | not sent (chunks have no document ID) |

Every cited source includes an excerpt. If the model omits a quote or its words do not match the cited chunk, the API returns that complete chunk as the excerpt.
