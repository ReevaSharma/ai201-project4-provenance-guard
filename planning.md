# Provenance Guard — Planning

## 1. Detection Signals

**Signal 1: LLM-based classification (Groq, llama-3.3-70b-versatile)**
- Measures: holistic semantic/stylistic coherence — does the text "read" like something a model would produce (generic phrasing, hedging language, overly tidy structure vs. specific detail, typos, tangents, strong opinions).
- Output format: a float 0.0–1.0 (`ai_likelihood`), plus a one-sentence `reasoning` string. Falls back to a neutral 0.5 with an error note if the API call or JSON parse fails, rather than crashing the request.
- Blind spot: can be fooled by AI text that's been heavily human-edited, and can be biased against formal-but-genuinely-human writing (academic prose, non-native speakers writing carefully).

**Signal 2: Stylometric heuristics (pure Python)**
- Measures: sentence-length coefficient of variation (uniformity of sentence length) and type-token ratio (vocabulary diversity). Low variance + low diversity → more AI-like.
- Output format: a float 0.0–1.0. Returns a neutral 0.5 with a `note` if the text has fewer than 2 sentences or 5 words — not enough data for variance/TTR to mean anything.
- Blind spot: unreliable on short text (see Edge Cases below) — a 2-3 sentence sample doesn't give enough data points for variance to be meaningful, so it can swing based on one unusually long or short sentence. Also blind to content: a human writer with naturally uniform, plain-vocabulary style scores as AI-like regardless of what they actually wrote.

**Combining them:**
Weighted average: `confidence = 0.6 × llm_score + 0.4 × stylometric_score`. LLM classification is weighted higher because it's a holistic judgment with fewer edge-case failure modes; stylometrics is weighted lower because it's a narrower structural signal that's specifically unreliable on short submissions. These two signals are genuinely independent — one semantic, one structural — which is why disagreement between them (see Edge Cases) is informative rather than just noise.

## 2. Uncertainty Representation

- A confidence score of 0.6 means: more signal toward AI-generated than not, but not confidently so — it sits in the "uncertain" band and should not be presented to a user as a firm verdict either way.
- Raw signal outputs (each already a calibrated 0–1 float) are combined via the weighted average above — no additional calibration layer on top, since both underlying signals were designed to output values already anchored to "AI-likelihood."
- Thresholds:
  - Likely AI: confidence ≥ 0.7
  - Uncertain: 0.3 < confidence < 0.7
  - Likely human: confidence ≤ 0.3

## 3. Transparency Label Design

| Variant | Exact text shown to user |
|---|---|
| High-confidence AI | "This content shows strong signs of AI generation. If you believe this classification is wrong, you can appeal it." |
| High-confidence human | "This content shows strong signs of human authorship." |
| Uncertain | "We couldn't confidently determine whether this content is AI-generated or human-written. Treat this classification as inconclusive." |

The AI-flagged variant deliberately says "shows strong signs of," not "is AI-generated" — a declarative accusation is a bigger reputational risk to a wrongly-flagged human creator than a hedged one, consistent with treating false positives as worse than false negatives. It also proactively surfaces the appeal option, since that's the case where being wrong matters most.

## 4. Appeals Workflow

- Who can appeal: the original creator, referencing their submission's `content_id`
- What they submit: `content_id` and `creator_reasoning` (free text explaining why they believe the classification is wrong)
- What happens on receipt: the matching audit-log entry's status changes to `under_review`; the appeal (reasoning + timestamp) is logged alongside the original decision. No automated re-classification.
- What a human reviewer would see: the original signal scores, combined confidence, and label, plus the creator's reasoning and appeal timestamp — enough context to make a manual call without re-running detection

## 5. Anticipated Edge Cases

1. **Short AI-generated text causing signal disagreement.** A 2-3 sentence AI-generated sample can score high on signal 1 (LLM correctly flags generic/formal phrasing) but low on signal 2, because there aren't enough sentences for sentence-length variance to be meaningful — one slightly longer or shorter sentence swings the variance disproportionately. Observed directly in testing: a clearly AI-generated 3-sentence sample scored 0.9 on signal 1 but only 0.121 on signal 2, pulling the combined score to 0.588 ("uncertain") instead of "likely AI." This is treated as intentional caution rather than a bug — see Spec Reflection in README — but it's a real, documented failure mode of the stylometric signal on short submissions.
2. **A non-native English speaker's formal, careful writing scoring as AI-leaning.** Formal academic-style prose (e.g., about monetary policy) can score in the "uncertain" band on both signals even when genuinely human-written, since formal register overlaps with the generic/tidy phrasing signal 1 looks for. This is exactly the false-positive risk the appeals workflow exists to catch.

## Architecture

```
SUBMISSION FLOW
================
Client
  |  POST /submit {text, creator_id}
  v
Flask route: /submit
  |
  |--> signal_llm_classification(text)   [signal_1.py]
  |       -> {score, reasoning, raw_ok}
  |
  |--> signal_stylometric(text)          [signal_2.py]
  |       -> {score, sentence_count, sentence_length_variance, type_token_ratio}
  |
  |--> combine_signals(signal1, signal2) [scoring.py]
  |       -> {confidence, attribution}
  |
  |--> (Milestone 5) label_for_confidence(confidence) -> label text
  |
  |--> log_entry({content_id, creator_id, attribution, confidence,
  |               llm_score, stylometric_score, status: "classified"})
  v
Response: {content_id, attribution, confidence, label, signals}

APPEAL FLOW
===========
Client
  |  POST /appeal {content_id, creator_reasoning}
  v
Flask route: /appeal
  |
  |--> find_entry_by_content_id(content_id)
  |--> update status -> "under_review"
  |--> log_entry({content_id, appeal_reasoning, status: "under_review"})
  v
Response: {content_id, status: "under_review", message}
```

Submission flow: a piece of text enters through `/submit`, runs through both detection signals independently, gets combined into one confidence score and attribution bucket, mapped to transparency-label text, and every step of that is written to the audit log before the response goes back to the client. Appeal flow: a creator submits their `content_id` and reasoning to `/appeal`, which looks up the original decision, flips its status to `under_review`, and logs the appeal alongside the original entry — no automated re-classification happens, this just flags the case for human review.

## AI Tool Plan

**M3 (submission endpoint + signal 1)**
- Spec sections given to AI: detection signals section (signal 1 description) + architecture diagram (submission flow)
- What I asked for: Flask app skeleton with `POST /submit` route + the `signal_llm_classification` function using Groq
- Verification: ran `signal_llm_classification` standalone via `python signal_1.py` on an AI-ish and human-ish sample before wiring it into the endpoint; confirmed via curl that `/submit` returns a real `content_id` and score, and that `/log` shows the entry

**M4 (signal 2 + confidence scoring)**
- Spec sections given to AI: detection signals section (signal 2 description) + uncertainty representation (thresholds) + architecture diagram
- What I asked for: the `signal_stylometric` function (sentence-length CV + type-token ratio) and `combine_signals` (weighted average + threshold bucketing)
- Verification: tested against the 4 sample inputs from the project doc (clear AI, clear human, 2 borderline). Confirmed scores spread meaningfully across the range; investigated one case where signal 1 and signal 2 disagreed sharply (see Edge Cases) rather than just accepting the combined number at face value.

**M5 (production layer)**
- Spec sections given to AI: transparency label variants + appeals workflow section + architecture diagram (appeal flow)
- What I'll ask for: label generation function + the `/appeal` endpoint
- Verification: test all three label variants are reachable; test that an appeal updates status correctly and appears in `/log`

## Stretch Features (update before starting any)

- [ ] Ensemble detection
- [ ] Provenance certificate
- [ ] Analytics dashboard
- [ ] Multi-modal support