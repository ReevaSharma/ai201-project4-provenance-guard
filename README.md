# Provenance Guard

A backend system that classifies submitted text as likely human-written, likely AI-generated, or uncertain — with a transparent confidence score, plain-language label, appeals workflow, rate limiting, and structured audit logging.

## Architecture Overview

A submission enters through `POST /submit`, runs through two independent detection signals, gets combined into a single confidence score, mapped to a transparency label, and logged — all before the response is returned. Appeals come in through `POST /appeal`, referencing the original `content_id`; this updates the entry's status to `under_review` and logs the creator's reasoning alongside the original decision. See `planning.md` for the full diagram.

**File layout:**
- `app.py` — Flask routes + audit log
- `signal_1.py` — LLM-based classification (Groq)
- `signal_2.py` — stylometric heuristics
- `scoring.py` — combines both signals into one confidence score

## Detection Signals

**Signal 1 — LLM classification (Groq, llama-3.3-70b-versatile).** Sends the text to the model with a prompt asking it to judge human vs. AI authorship, returning a 0–1 `ai_likelihood` score plus a one-sentence reasoning string. Captures holistic semantic/stylistic coherence. Misses: can be fooled by heavily-edited AI text, and can be biased against formal-but-genuinely-human writing.

**Signal 2 — Stylometric heuristics (pure Python).** Computes sentence-length coefficient of variation and type-token ratio (vocabulary diversity) — no external libraries. AI text tends toward more uniform sentence lengths and can be more repetitive in word choice. Misses: unreliable on short text (fewer than ~3 sentences doesn't give variance enough to work with), and blind to content — a human with a naturally plain, uniform style scores as AI-like regardless of what they wrote.

These two signals are intentionally independent — one semantic, one structural — so where they disagree is itself informative (see Known Limitations).

## Confidence Scoring

Combined via a weighted average: `confidence = 0.6 × llm_score + 0.4 × stylometric_score`. LLM classification is weighted higher because it's a more holistic judgment; stylometrics is weighted lower because of its documented short-text blind spot.

Thresholds: **≥ 0.7 → likely AI**, **0.3–0.7 → uncertain**, **≤ 0.3 → likely human**.

**Example — high confidence:** submitting a casual, opinionated restaurant review ("ok so i finally tried that new ramen place downtown and honestly? underwhelming...") produced signal 1 = 0.1, signal 2 = 0.0, **combined confidence = 0.06 → likely_human**.

**Example — lower confidence:** submitting formal academic-style prose about monetary policy produced signal 1 = 0.8, signal 2 = 0.244, **combined confidence = 0.578 → uncertain** — correctly reflecting that formal, generic-sounding human writing doesn't get confidently misclassified either way.

*(To validate: tested against 4 deliberately chosen inputs spanning clear-AI, clear-human, and two borderline cases; scores spread meaningfully across the range rather than clustering.)*

## Transparency Label

| Variant | Exact text |
|---|---|
| High-confidence AI (confidence ≥ 0.7) | "This content shows strong signs of AI generation. If you believe this classification is wrong, you can appeal it." |
| High-confidence human (confidence ≤ 0.3) | "This content shows strong signs of human authorship." |
| Uncertain (0.3 < confidence < 0.7) | "We couldn't confidently determine whether this content is AI-generated or human-written. Treat this classification as inconclusive." |

The AI-flagged label deliberately hedges ("shows strong signs of," not "is AI-generated") and surfaces the appeal path directly, since a false accusation is more damaging to a creator than a missed detection.

## Rate Limiting

`/submit` is limited to **10 requests per minute and 100 per day per IP** (via Flask-Limiter, in-memory storage).

Reasoning: a real creator submitting their own work would rarely submit more than a handful of pieces in a single sitting — 10/minute comfortably covers someone testing or resubmitting edited drafts without feeling throttled. 100/day caps sustained usage well above what a single legitimate user would need, while still blocking a script attempting to flood the endpoint with rapid repeated calls. These aren't tuned against real production traffic, just calibrated to "generous for a person, restrictive for a bot."

Test evidence — 12 rapid requests against the 10/minute limit:
```
200
200
200
200
200
200
200
200
200
200
429
429
```
First 10 succeeded, the next 2 were correctly rejected once the limit was hit.

## Audit Log

Every submission and appeal is written to `audit_log.jsonl` as a structured entry. Sample entries (from actual testing):

```json
{
    "attribution": "uncertain",
    "confidence": 0.588,
    "content_id": "3cf2c1bb-1957-4c19-9b7f-4fbd87135d8c",
    "llm_score": 0.9,
    "stylometric_score": 0.121,
    "status": "classified",
    "timestamp": "2026-07-05T02:10:16.083394+00:00"
}
```
```json
{
    "attribution": "likely_human",
    "confidence": 0.06,
    "content_id": "2e38f401-967e-48fd-81e0-6a2adfa3c549",
    "llm_score": 0.1,
    "stylometric_score": 0.0,
    "status": "classified",
    "timestamp": "2026-07-05T02:10:20.597650+00:00"
}
```
```json
{
    "appeal_reasoning": "I wrote this myself.",
    "content_id": "feccc0cf-26e1-4532-8a21-91d847e7fdcf",
    "original_attribution": "uncertain",
    "original_confidence": 0.578,
    "status": "under_review",
    "timestamp": "2026-07-05T02:11:55.408981+00:00"
}
```

The log is append-only: an appeal is written as a new entry referencing the original `content_id` rather than mutating history, so `GET /log` always shows the full sequence of what happened to a piece of content, including its current status.

## Known Limitations

**Short AI-generated text can produce disagreeing signals.** In testing, a 3-sentence clearly-AI-generated sample scored 0.9 on signal 1 but only 0.121 on signal 2 — the stylometric signal doesn't have enough sentences to compute meaningful variance, so it read the text as more "human-like" than it is. The combined score landed at 0.588 ("uncertain") rather than confidently "likely AI." This is treated as intentional: since a false positive (flagging a human's real work as AI) is worse than a false negative on a creative platform, falling back to "uncertain" when signals disagree is the safer failure mode — but it does mean genuinely short AI submissions may not get confidently flagged.

## Spec Reflection

**How the spec helped:** deciding the confidence thresholds (0.7 / 0.3) and label wording in `planning.md` *before* writing any scoring code meant that when the two signals disagreed sharply during testing (see Known Limitations), I had a clear standard to check the output against — "does 0.588 land where 0.588 should land, given the thresholds I already committed to" — rather than deciding after the fact whether the number "looked right."

**Where implementation diverged from the spec:** the original plan treated the audit log as something that could be mutated in place when an appeal came in (update the existing entry's status field). In practice, using a JSON-lines file made an append-only design much simpler — an appeal is logged as a new entry referencing the original `content_id` and the original decision's confidence/attribution, rather than editing history. This still satisfies the requirement (the appeal shows up in `/log` with `status: under_review`), but it means "current status" for a given `content_id` is technically "whatever the most recent entry for that ID says," not a single mutable field.

## AI Usage

**Instance 1:** Used Claude to generate the initial Flask skeleton and `signal_llm_classification` function from the detection-signals section of `planning.md`. Reviewed the function signature against the spec before wiring it into the endpoint, and tested it standalone (`python signal_1.py`) on sample inputs first.

**Instance 2:** Used Claude to generate `signal_stylometric` and `combine_signals` from the uncertainty-representation spec. Tested the combined scoring against 4 deliberately chosen inputs (clear AI, clear human, 2 borderline) rather than accepting the generated thresholds at face value — this testing surfaced the signal-disagreement edge case documented above, which wasn't something the AI-generated code flagged on its own.

**Instance 3:** Used Claude to generate the label mapping function, the `/appeal` endpoint, and the Flask-Limiter setup from the transparency-label and appeals-workflow sections of `planning.md`. Reviewed the generated label text against the false-positive-caution principle established earlier and revised the AI-flagged label to hedge ("shows strong signs of" rather than a flat statement) and surface the appeal option directly — the first draft was more declarative than the spec's stated design intent called for. Also verified the rate limit empirically (10×200, then 429s) rather than trusting the configuration alone.