# Model service (RAG backend)

Takes the rule chunks from the data pipeline, embeds and stores them, and answers
rules questions with citations for the API.

```
chunks (Mae) -> index.py -> S3 vector index -> retrieve.py -> generate.py -> answer.py -> API (Cameron)
```

## Start here

You only need the part with your name on it. Questions go to Boston.

### Mae: indexing your chunks

After your pipeline writes chunks to S3, one command embeds them and makes them searchable.
Run it from the `model/` folder:

```
pip install -r requirements.txt
python -m arbiter.index s3://<your-bucket>/data/chunks/
```

It prints `Indexed N chunks into <bucket>/<index>` when it finishes.

What to know:

- **Input:** every `.jsonl` or `.json` file under the prefix. It also takes a local file or folder, which is handy for testing.
- **Required in every chunk:** `chunk_id`, `text`, `metadata.game_id`, `metadata.authority`, `metadata.source_title`. A chunk missing one stops the run with a message naming the chunk and the field.
- **Changed chunks:** re-run the command. A chunk with the same `chunk_id` replaces the old one.
- **Removed chunks:** a chunk you delete from S3 stays in the index. Tell Boston if you need one taken out.
- **New games:** for now the game's `game_id` must be listed in `arbiter/games.json`, or the run stops. Add a line there (`"game-id": "Display Name"`) when you add a game.
- **Permissions:** whatever runs the command must be able to read your bucket, call Titan Embed v2 on Bedrock, and write to the vector bucket.
- **Which index:** it writes to the vector bucket named in `ARBITER_VECTOR_BUCKET` (default `bga-dev-vectors`).

### Cameron: calling the backend from your Lambda

Two functions are all you call:

```python
from arbiter.answer import answer_question, list_games

answer_question("Catan", "Can a player win during the special building phase?")
# {"game_name": "Catan", "answer": "...", "sources": [{...}, ...]}

list_games()
# ["Catan", "Ticket to Ride: Europe"]
```

What to know:

- **What you add:** `request_id` and `conversation_id`. The backend returns the other three fields of the `/v1/chat` response, with `sources` already in the contract's format.
- **No ruling:** an unknown game or an uncovered question is not an error. `answer` is "I couldn't find a ruling for that question in my sources." and `sources` is `[]`.
- **Errors:** the functions do not validate input. Check `game_name` and `query` yourself. A failed AWS call raises an exception.
- **Packaging:** bundle the `model/arbiter/` folder into your Lambda package, plus `boto3` from `requirements.txt` (S3 Vectors is recent, so do not rely on the version built into the Lambda runtime).
- **Timeout:** set the Lambda timeout to at least 15 seconds. An answer takes about 2.5 seconds and Lambda's default is 3.
- **Environment variable:** set `ARBITER_VECTOR_BUCKET` to the `vector_bucket_name` output from `infra/modules/app/model.tf`.
- **Permissions:** the Lambda role must be able to call Claude Haiku 4.5 and Titan Embed v2 on Bedrock and query the vector index.
- **Baseline for evaluation:** `answer_question(game, query, use_retrieval=False)` runs the same model with no passages and returns no sources.
- **Example:** `arbiter/handler.py` is a working handler for both routes that you can copy from.

## What each file does

| File | Job |
|---|---|
| `arbiter/config.py` | Every setting: model IDs, vector bucket and index, `top_k` |
| `arbiter/games.json` | Maps `game_id` in the chunks to the display name in the API |
| `arbiter/chunks.py` | Reads chunk records (local file, folder or `s3://` prefix) and checks required fields |
| `arbiter/index.py` | Embeds each chunk with Titan Embed v2 and writes it to the vector index |
| `arbiter/retrieve.py` | Embeds the question and searches the index, filtered to one game |
| `arbiter/generate.py` | The prompt and the one call to Claude Haiku 4.5 |
| `arbiter/answer.py` | `answer_question` and `list_games`, the functions the API calls |
| `arbiter/handler.py` | Thin Lambda handler for `POST /v1/chat` and `GET /v1/games` |
| `../infra/modules/app/model.tf` | The vector bucket and index |

## Run the tests

No AWS access needed.

```
pip install -r model/requirements-dev.txt
python -m pytest model/tests -v
```

## Index chunks

Run from the `model/` folder with AWS credentials that can call Bedrock and S3 Vectors.

```
python -m arbiter.index tests/sample_chunks.jsonl
python -m arbiter.index s3://<bucket>/<prefix>/
```

- Input can be JSON Lines, a JSON array, or one JSON object per file.
- Re-running is safe. A chunk with the same `chunk_id` replaces the old one.
- A chunk whose `game_id` is not in `games.json` stops the run. Add the game there first.
- A chunk removed from the source is not removed from the index.

## Ask a question

```python
from arbiter.answer import answer_question
answer_question("Catan", "Can a player win during the special building phase?")
# {"game_name": "Catan", "answer": "...", "sources": [...]}
```

- An unknown game, or a question the sources do not cover, returns
  "I couldn't find a ruling for that question in my sources." with `"sources": []`.
- A ruling that rests only on unofficial sources starts with
  "I found no official ruling in my sources. Unofficial ruling:".
- `use_retrieval=False` is the evaluation baseline: same model, no passages, no sources.
- `history` takes earlier turns as `[{"role": "user" | "assistant", "content": "..."}]`.
  The handler does not store conversations; it only passes `conversation_id` through.

## Settings

| Environment variable | Default |
|---|---|
| `AWS_REGION` | `us-east-1` |
| `ARBITER_VECTOR_BUCKET` | `bga-dev-vectors` |
| `ARBITER_VECTOR_INDEX` | `rules-chunks` |
| `ARBITER_TOP_K` | `5` |
| `ARBITER_ANSWER_MODEL_ID` | `us.anthropic.claude-haiku-4-5-20251001-v1:0` |

## How a chunk becomes a citation

| API source field | Chunk field |
|---|---|
| `authority`, `source_title`, `source_type`, `source_url`, `source_version`, `section`, `page` | same name in `metadata` |
| `source_name` | `metadata.source_id` |
| `excerpt` | `text` |
| `document_id` | not sent (chunks have no document ID) |
