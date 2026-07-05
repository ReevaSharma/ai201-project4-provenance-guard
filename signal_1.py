"""
Signal 1: LLM-based classification via Groq.

Captures: holistic semantic/stylistic coherence -- does the text 'read'
like something a model would produce.

Blind spot: can be fooled by AI text that has been heavily human-edited,
and can be biased against formal-but-genuinely-human writing (e.g.
academic prose, non-native speakers writing carefully).
"""

import os
import json
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

_client = Groq(api_key=os.environ.get("GROQ_API_KEY"))
LLM_MODEL = "llama-3.3-70b-versatile"

_SYSTEM_PROMPT = """You are a careful text-attribution assistant. Given a piece of \
writing, assess whether it reads as human-written or AI-generated.

Respond with ONLY a JSON object, no other text, in this exact shape:
{"ai_likelihood": <float 0.0-1.0>, "reasoning": "<one short sentence>"}

Where ai_likelihood is your estimate of the probability the text was \
AI-generated (0.0 = certainly human, 1.0 = certainly AI). Consider things \
like: unnatural uniformity, generic phrasing, hedging language ("it is \
important to note"), lack of specific/idiosyncratic detail, and overly \
tidy structure as signs of AI generation. Consider typos, tangents, strong \
opinions, and specific personal detail as signs of human writing."""


def signal_llm_classification(text: str) -> dict:
    """
    Returns:
        {"score": float 0.0-1.0, "reasoning": str, "raw_ok": bool}
        score is the AI-likelihood; raw_ok is False if we had to fall
        back on a default due to an API/parsing error.
    """
    try:
        response = _client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
            temperature=0.0,
            max_tokens=200,
        )
        raw = response.choices[0].message.content.strip()
        parsed = json.loads(raw)
        score = float(parsed["ai_likelihood"])
        score = max(0.0, min(1.0, score))  # clamp defensively
        return {
            "score": score,
            "reasoning": parsed.get("reasoning", ""),
            "raw_ok": True,
        }
    except Exception as e:
        # Fail safe: don't crash the endpoint on an API/parse error --
        # return a neutral score and flag it so it's visible in the log.
        return {
            "score": 0.5,
            "reasoning": f"signal_llm_classification failed: {e}",
            "raw_ok": False,
        }


if __name__ == "__main__":
    # Quick manual test -- run `python signal_1.py` to sanity check this
    # signal in isolation before wiring it into the Flask app.
    samples = [
        (
            "AI-ish",
            "Artificial intelligence represents a transformative paradigm "
            "shift in modern society. It is important to note that while "
            "the benefits of AI are numerous, it is equally essential to "
            "consider the ethical implications.",
        ),
        (
            "human-ish",
            "ok so i finally tried that new ramen place downtown and "
            "honestly? underwhelming. the broth was fine but they put WAY "
            "too much sodium in it and i was thirsty for like three hours "
            "after.",
        ),
    ]
    for label, txt in samples:
        result = signal_llm_classification(txt)
        print(f"[{label}] -> {result}")