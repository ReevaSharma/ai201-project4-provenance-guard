import os
import json
import uuid
from datetime import datetime, timezone

from flask import Flask, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

from signal_1 import signal_llm_classification
from signal_2 import signal_stylometric
from scoring import combine_signals
from labels import label_for_confidence

load_dotenv()

app = Flask(__name__)

# Rate limiting: applied to /submit only. See README for the reasoning
# behind these specific numbers.
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)

LOG_PATH = os.path.join(os.path.dirname(__file__), "audit_log.jsonl")


# ---------------------------------------------------------------------------
# Audit log (JSON-lines file)
# ---------------------------------------------------------------------------

def log_entry(entry: dict) -> dict:
    """Append a structured entry to the audit log, return what was written."""
    entry = dict(entry)
    entry.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")
    return entry


def get_log(limit: int = 50) -> list:
    """Return the most recent `limit` entries, newest first."""
    if not os.path.exists(LOG_PATH):
        return []
    with open(LOG_PATH, "r") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    return list(reversed(lines))[:limit]


def find_entry_by_content_id(content_id: str):
    """Look up the most recent log entry for a given content_id."""
    for entry in get_log(limit=10_000):
        if entry.get("content_id") == content_id:
            return entry
    return None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute;100 per day")
def submit():
    data = request.get_json(silent=True) or {}
    text = data.get("text")
    creator_id = data.get("creator_id")

    if not text or not creator_id:
        return jsonify({"error": "text and creator_id are required"}), 400

    content_id = str(uuid.uuid4())

    signal1 = signal_llm_classification(text)
    signal2 = signal_stylometric(text)
    combined = combine_signals(signal1, signal2)
    label = label_for_confidence(combined["confidence"])

    entry = log_entry({
        "content_id": content_id,
        "creator_id": creator_id,
        "attribution": combined["attribution"],
        "confidence": combined["confidence"],
        "llm_score": signal1["score"],
        "llm_reasoning": signal1["reasoning"],
        "stylometric_score": signal2["score"],
        "stylometric_details": {
            "sentence_count": signal2["sentence_count"],
            "sentence_length_variance": signal2["sentence_length_variance"],
            "type_token_ratio": signal2["type_token_ratio"],
        },
        "label": label,
        "status": "classified",
    })

    return jsonify({
        "content_id": content_id,
        "attribution": entry["attribution"],
        "confidence": entry["confidence"],
        "label": label,
        "signals": {
            "llm_classification": signal1,
            "stylometric": signal2,
        },
    })


@app.route("/appeal", methods=["POST"])
def appeal():
    data = request.get_json(silent=True) or {}
    content_id = data.get("content_id")
    creator_reasoning = data.get("creator_reasoning")

    if not content_id or not creator_reasoning:
        return jsonify({"error": "content_id and creator_reasoning are required"}), 400

    original = find_entry_by_content_id(content_id)
    if original is None:
        return jsonify({"error": f"no submission found for content_id {content_id}"}), 404

    # The audit log is append-only (JSON-lines), so an appeal is recorded
    # as a new entry referencing the original decision rather than
    # mutating history in place. get_log() / find_entry_by_content_id()
    # both return the most recent matching entry, so this new entry
    # becomes the "current" status for this content_id going forward.
    entry = log_entry({
        "content_id": content_id,
        "creator_id": original.get("creator_id"),
        "status": "under_review",
        "appeal_reasoning": creator_reasoning,
        "original_confidence": original.get("confidence"),
        "original_attribution": original.get("attribution"),
    })

    return jsonify({
        "content_id": content_id,
        "status": entry["status"],
        "message": "Appeal received and logged for human review.",
    })


@app.route("/log", methods=["GET"])
def log():
    return jsonify({"entries": get_log()})


if __name__ == "__main__":
    app.run(debug=True, port=5000)