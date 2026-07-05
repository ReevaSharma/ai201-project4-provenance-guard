"""
Signal 2: Stylometric heuristics (pure Python, no external libraries).

Captures: measurable statistical properties of the writing -- sentence
length variance and vocabulary diversity (type-token ratio). AI text
tends to be more uniform (low sentence-length variance) and can be more
repetitive in word choice; human writing tends to vary more in both.

Blind spot: short texts don't give enough data for variance/TTR to be
meaningful (a 1-2 sentence submission will look "uniform" simply because
there's nothing to vary against). Also blind to content -- a human
writer who happens to write in short, uniform sentences will score as
AI-like here even though signal 1 might disagree.
"""

import re
import statistics


def _split_sentences(text: str) -> list:
    # Simple sentence splitter -- good enough for heuristics, not NLP-grade.
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s for s in sentences if s.strip()]


def signal_stylometric(text: str) -> dict:
    """
    Returns:
        {"score": float 0.0-1.0, "sentence_count": int,
         "sentence_length_variance": float | None,
         "type_token_ratio": float | None}
        score is the AI-likelihood; higher = more uniform/repetitive.
    """
    sentences = _split_sentences(text)
    words = re.findall(r"[A-Za-z']+", text.lower())

    if len(sentences) < 2 or len(words) < 5:
        # Not enough data for variance/TTR to mean anything -- return a
        # neutral score rather than a misleadingly confident one.
        return {
            "score": 0.5,
            "sentence_count": len(sentences),
            "sentence_length_variance": None,
            "type_token_ratio": None,
            "note": "text too short for reliable stylometric signal",
        }

    sentence_lengths = [len(re.findall(r"[A-Za-z']+", s)) for s in sentences]
    length_variance = statistics.pvariance(sentence_lengths)
    mean_length = statistics.mean(sentence_lengths)
    # Coefficient of variation -- normalizes variance by sentence length,
    # so a 20-word vs 4-word sentence swing doesn't just reflect longer text.
    cv = (length_variance ** 0.5) / mean_length if mean_length else 0

    ttr = len(set(words)) / len(words)

    # Lower CV (uniform sentence lengths) and lower TTR (repetitive
    # vocabulary) both push toward "AI-like." Map each onto a 0-1
    # AI-likelihood scale, then average them.
    #
    # These cutoffs (cv=0.5, ttr=0.6) are rough starting points based on
    # informal comparison of the sample AI/human texts in the project
    # doc -- documented here so they're easy to revisit if scores don't
    # match intuition during testing.
    cv_ai_score = max(0.0, min(1.0, 1 - (cv / 0.5)))
    ttr_ai_score = max(0.0, min(1.0, 1 - (ttr / 0.6)))

    score = (cv_ai_score + ttr_ai_score) / 2

    return {
        "score": round(score, 3),
        "sentence_count": len(sentences),
        "sentence_length_variance": round(length_variance, 2),
        "type_token_ratio": round(ttr, 3),
    }


if __name__ == "__main__":
    # Quick manual test -- run `python signal_2.py` to sanity check this
    # signal in isolation before wiring it into the Flask app.
    samples = [
        (
            "AI-ish",
            "Artificial intelligence represents a transformative paradigm "
            "shift in modern society. It is important to note that while "
            "the benefits of AI are numerous, it is equally essential to "
            "consider the ethical implications. Furthermore, stakeholders "
            "across various sectors must collaborate to ensure responsible "
            "deployment.",
        ),
        (
            "human-ish",
            "ok so i finally tried that new ramen place downtown and "
            "honestly? underwhelming. the broth was fine but they put WAY "
            "too much sodium in it and i was thirsty for like three hours "
            "after. my friend got the spicy version and said it was better.",
        ),
    ]
    for label, txt in samples:
        result = signal_stylometric(txt)
        print(f"[{label}] -> {result}")