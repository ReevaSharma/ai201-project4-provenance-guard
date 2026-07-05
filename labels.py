"""
Transparency labels for Provenance Guard.

Maps a confidence score to the exact plain-language text shown to a
reader on the platform. Thresholds are imported from scoring.py so
there's a single source of truth for where the bands split.
"""

from scoring import THRESHOLD_LIKELY_AI, THRESHOLD_LIKELY_HUMAN

LABEL_LIKELY_AI = (
    "This content shows strong signs of AI generation. If you believe "
    "this classification is wrong, you can appeal it."
)

LABEL_LIKELY_HUMAN = (
    "This content shows strong signs of human authorship."
)

LABEL_UNCERTAIN = (
    "We couldn't confidently determine whether this content is "
    "AI-generated or human-written. Treat this classification as "
    "inconclusive."
)


def label_for_confidence(confidence: float) -> str:
    """
    Returns the exact label text for a given confidence score, using the
    same thresholds as the attribution bucket in scoring.py.
    """
    if confidence >= THRESHOLD_LIKELY_AI:
        return LABEL_LIKELY_AI
    elif confidence <= THRESHOLD_LIKELY_HUMAN:
        return LABEL_LIKELY_HUMAN
    else:
        return LABEL_UNCERTAIN


if __name__ == "__main__":
    # Quick manual check that all three bands are reachable.
    for score in [0.05, 0.3, 0.5, 0.7, 0.95]:
        print(f"confidence={score} -> {label_for_confidence(score)}")