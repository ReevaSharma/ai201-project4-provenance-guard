"""
Combined confidence scoring for Provenance Guard.

Takes the outputs of signal 1 (LLM classification) and signal 2
(stylometric heuristics) and combines them into a single confidence
score + coarse attribution bucket.
"""

# Signal weights: LLM classification is weighted higher because it
# captures semantic coherence holistically, while stylometrics is a
# narrower structural signal with known blind spots on short text.
LLM_WEIGHT = 0.6
STYLOMETRIC_WEIGHT = 0.4

# Thresholds separating the three label bands (label text itself is
# implemented in Milestone 5). Kept here, not buried in the route, so
# they're easy to tune against planning.md.
THRESHOLD_LIKELY_AI = 0.7
THRESHOLD_LIKELY_HUMAN = 0.3


def combine_signals(llm_result: dict, stylometric_result: dict) -> dict:
    """
    Combine signal 1 + signal 2 into a single confidence score and a
    coarse attribution bucket. Confidence is the AI-likelihood (0 =
    confidently human, 1 = confidently AI); "uncertain" sits in the
    middle band rather than being forced to pick a side.

    Returns:
        {"confidence": float 0.0-1.0, "attribution": str}
        attribution is one of "likely_ai", "uncertain", "likely_human".
    """
    confidence = round(
        LLM_WEIGHT * llm_result["score"]
        + STYLOMETRIC_WEIGHT * stylometric_result["score"],
        3,
    )

    if confidence >= THRESHOLD_LIKELY_AI:
        attribution = "likely_ai"
    elif confidence <= THRESHOLD_LIKELY_HUMAN:
        attribution = "likely_human"
    else:
        attribution = "uncertain"

    return {"confidence": confidence, "attribution": attribution}