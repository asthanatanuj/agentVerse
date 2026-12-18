"""Transparent rehearsal checklist. No simulated provider responses."""

import re

from scoring import Mark, Review, measure

SIGNALS = {
    "technical": (
        ["api", "model", "built", "prototype", "tested", "demo"],
        "Show one input, the mechanism and its output.",
    ),
    "clarity": (
        ["problem", "waste", "need", "because", "users", "helps"],
        "Lead with a specific user's problem.",
    ),
    "innovation": (
        ["unlike", "instead", "compared", "faster", "first"],
        "Contrast the product with an existing workaround.",
    ),
    "persuasion": (
        ["pilot", "saved", "save", "reduced", "customers", "value"],
        "Quantify a benefit with a measured result.",
    ),
    "coverage": (
        ["demo", "problem", "solution", "impact", "next"],
        "Connect the problem, demo and outcome.",
    ),
}


def checklist(text, rubric, seconds):
    sentences = re.split(r"(?<=[.!?])\s+", text)
    marks = []
    for c in rubric.criteria:
        score = None
        quotes = []
        tip = "Requires a live review or a recording."
        if c.id == "delivery" and seconds:
            pace = measure(text, seconds)["wpm"]
            score = max(0, 100 - max(0, abs(pace - 140) - 20))
            tip = f"Estimated {pace} words/min. Try 120–160 and pause after the key claim."
            quotes = [text[:100].strip()]
        elif c.id in SIGNALS and (seconds or not c.audio_only):
            words, tip = SIGNALS[c.id]
            hits = [
                m.group()
                for m in re.finditer(
                    r"\b(?:" + "|".join(words) + r")\b", text, re.IGNORECASE
                )
            ]
            score = min(100, len({w.lower() for w in hits}) * 25)
            quotes = list(dict.fromkeys(hits))[:3] or [text[:80].strip()]
        marks.append(
            Mark(
                id=c.id,
                score=score,
                status="assessed" if score is not None else "unverified",
                evidence=quotes,
                feedback=tip,
            )
        )
    # Extractive rewrite keeps original sentences intact and prioritizes the problem.
    ordered = sorted(
        sentences,
        key=lambda s: (
            0
            if re.search(r"\b(problem|struggle|waste|need)\b", s, re.IGNORECASE)
            else 1
        ),
    )
    script = ""
    for line in dict.fromkeys(ordered):
        candidate = (script + " " + line).strip()
        if len(candidate.encode()) > 3000 or len(candidate.split()) > 400:
            break
        script = candidate
    if not script:
        raise ValueError
    observed = sorted([m for m in marks if m.score is not None], key=lambda m: m.score)
    return Review(
        transcript=text,
        criteria=marks,
        strengths=[f"Strongest checklist signal: {observed[-1].id}."]
        if observed and observed[-1].score
        else [],
        improvements=[m.feedback for m in observed[:3]]
        or ["Use a supported rubric or add a recording."],
        follow_up_questions=[
            "Which result could you demonstrate to a skeptical customer?"
        ],
        improved_script=script,
        confirm=[
            "Verify all claims. Offline editing only reorders and removes duplicate sentences."
        ],
    )
