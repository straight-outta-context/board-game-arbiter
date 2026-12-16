"""Fetch selected BGG game metadata and submit changed records to ingestion."""

import hashlib
from html import escape
import json
import os
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import boto3

s3 = boto3.client("s3")
sfn = boto3.client("stepfunctions")
secrets = boto3.client("secretsmanager")

GAMES = [
    {"bgg_id": "13", "game_id": "catan", "game_name": "CATAN"},
    {"bgg_id": "9209", "game_id": "ticket-to-ride-europe", "game_name": "Ticket to Ride: Europe"},
]


def _text(item, selector):
    node = item.find(selector)
    return (node.attrib.get("value", "") if node is not None else "").strip()


def _fetch_xml(bgg_id, token):
    request = Request(
        f"https://boardgamegeek.com/xmlapi2/thing?id={bgg_id}&stats=1",
        headers={"Authorization": f"Bearer {token}", "User-Agent": "BoardGameArbiter/1.0"},
    )
    for attempt in range(5):
        try:
            with urlopen(request, timeout=30) as response:
                if response.status == 202:
                    time.sleep(min(30, 5 * (attempt + 1)))
                    continue
                return ET.fromstring(response.read())
        except HTTPError as exc:
            if exc.code in (429, 500, 503) and attempt < 4:
                time.sleep(min(60, 5 * (attempt + 1)))
                continue
            raise
        except URLError:
            if attempt == 4:
                raise
            time.sleep(min(60, 5 * (attempt + 1)))
    raise RuntimeError(f"BGG did not return game {bgg_id} after retries")


def _render(item, game):
    names = [node.attrib.get("value", "") for node in item.findall("name")]
    primary_name = next((n for n in item.findall("name") if n.attrib.get("type") == "primary"), None)
    description = " ".join((item.findtext("description") or "").split())
    min_players, max_players = _text(item, "minplayers"), _text(item, "maxplayers")
    playtime, min_age = _text(item, "playingtime"), _text(item, "minage")
    categories = [n.attrib.get("value", "") for n in item.findall("./link[@type='boardgamecategory']")]
    mechanics = [n.attrib.get("value", "") for n in item.findall("./link[@type='boardgamemechanic']")]
    stats = item.find("./statistics/ratings")
    rating = stats.find("average").attrib.get("value", "") if stats is not None and stats.find("average") is not None else ""
    fields = [
        f"Name: {escape(primary_name.attrib.get('value', game['game_name']) if primary_name is not None else game['game_name'])}",
        f"BGG game ID: {game['bgg_id']}",
        f"Alternate names: {escape(', '.join(names))}" if names else "",
        f"Players: {escape(min_players)}–{escape(max_players)}" if min_players and max_players else "",
        f"Playing time: {escape(playtime)} minutes" if playtime else "",
        f"Minimum age: {escape(min_age)}" if min_age else "",
        f"Categories: {escape(', '.join(categories))}" if categories else "",
        f"Mechanics: {escape(', '.join(mechanics))}" if mechanics else "",
        f"Average BGG rating: {escape(rating)}" if rating else "",
        f"Description: {escape(description)}" if description else "",
    ]
    return "<html><body><h1>BoardGameGeek game metadata</h1>" + "".join(f"<p>{v}</p>" for v in fields if v) + "</body></html>"


def _read_token():
    """Return the BGG token, or None while the Terraform-created secret has no value."""
    try:
        token = secrets.get_secret_value(SecretId=os.environ["BGA_BGG_TOKEN_SECRET_ARN"])["SecretString"]
    except Exception as exc:
        if getattr(exc, "response", {}).get("Error", {}).get("Code") == "ResourceNotFoundException":
            return None
        raise
    return token.strip() or None


def lambda_handler(event, context):
    bucket = os.environ["BGA_BUCKET"]
    state_machine = os.environ["BGA_INGESTION_STATE_MACHINE_ARN"]
    token = _read_token()
    if token is None:
        print("No BGG API token is stored in the secret yet, so the sync is skipped.")
        return {"results": [], "skipped": "no_token"}
    results = []
    for game in GAMES:
        root = _fetch_xml(game["bgg_id"], token)
        item = root.find("item")
        if item is None:
            raise RuntimeError(f"BGG response contained no game {game['bgg_id']}")
        html = _render(item, game)
        digest = hashlib.sha256(html.encode("utf-8")).hexdigest()
        state_key = f"bgg-state/{game['bgg_id']}.json"
        try:
            previous = json.loads(s3.get_object(Bucket=bucket, Key=state_key)["Body"].read())
        except s3.exceptions.NoSuchKey:
            previous = {}
        except Exception as exc:
            if getattr(exc, "response", {}).get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                previous = {}
            else:
                raise
        unchanged = previous.get("sha256") == digest
        execution_arn = previous.get("execution_arn")
        if unchanged and execution_arn:
            status = sfn.describe_execution(executionArn=execution_arn)["status"]
            if status in ("RUNNING", "SUCCEEDED"):
                results.append({"game_id": game["game_id"], "status": "unchanged" if status == "SUCCEEDED" else "already_processing"})
                time.sleep(5)
                continue
        elif unchanged:
            results.append({"game_id": game["game_id"], "status": "unchanged"})
            time.sleep(5)
            continue

        document_id = f"bgg-game-{game['bgg_id']}"
        raw_key = f"raw/{document_id}.html"
        s3.put_object(Bucket=bucket, Key=raw_key, Body=html.encode("utf-8"), ContentType="text/html; charset=utf-8")
        metadata = {
            "game_id": game["game_id"], "game_name": game["game_name"],
            "source_id": document_id, "source_name": "BoardGameGeek",
            "source_type": "external_game_metadata", "authority": "unofficial",
            "source_title": f"{game['game_name']} BoardGameGeek metadata",
            "source_url": f"https://boardgamegeek.com/boardgame/{game['bgg_id']}",
            "language": "en", "source_version": digest[:16],
        }
        execution = sfn.start_execution(
            stateMachineArn=state_machine,
            name=f"{document_id}-{digest[:8]}-{uuid.uuid4().hex[:8]}",
            input=json.dumps({"document_id": document_id, "raw_bucket": bucket, "raw_key": raw_key, "metadata": metadata}),
        )
        s3.put_object(
            Bucket=bucket,
            Key=state_key,
            Body=json.dumps({"sha256": digest, "execution_arn": execution["executionArn"]}).encode("utf-8"),
            ContentType="application/json",
        )
        results.append({"game_id": game["game_id"], "status": "submitted"})
        time.sleep(5)
    return {"results": results}
