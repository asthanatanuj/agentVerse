import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

VERSION = "coach-2.0"
MODEL = "google:gemini@3.1-flash-lite"
VOICE_MODEL = "fishaudio:s3@pro"
Short = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=450)
]
Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Criterion(Strict):
    id: Identifier
    name: str = Field(min_length=1, max_length=100)
    weight: int = Field(ge=1, le=100)
    audio_only: bool = False


DEFAULT = [
    {"id": k, "name": n, "weight": w, "audio_only": k == "delivery"}
    for k, n, w in [
        ("technical", "Technical depth and implementation", 25),
        ("clarity", "Clarity and storytelling", 20),
        ("innovation", "Innovation", 20),
        ("persuasion", "Persuasiveness and value", 15),
        ("delivery", "Delivery and pacing", 10),
        ("coverage", "Rubric coverage", 10),
    ]
]


class Rubric(Strict):
    criteria: list[Criterion] = Field(min_length=1, max_length=10)
    target_seconds: int = Field(default=180, ge=10, le=180)

    @model_validator(mode="after")
    def weights(self):
        if sum(c.weight for c in self.criteria) != 100 or len(
            {c.id for c in self.criteria}
        ) != len(self.criteria):
            raise ValueError("Use unique IDs and weights totaling 100.")
        return self


class Mark(Strict):
    id: Identifier
    score: int | None = Field(ge=0, le=100)
    status: Literal["assessed", "unverified"]
    evidence: list[Short] = Field(max_length=3)
    feedback: Short

    @model_validator(mode="after")
    def check(self):
        if (self.score is None) != (self.status == "unverified") or (
            self.score is not None and not self.evidence
        ):
            raise ValueError("Assessed scores require evidence.")
        return self


class Review(Strict):
    transcript: str = Field(min_length=1, max_length=16000)
    criteria: list[Mark] = Field(min_length=1, max_length=10)
    strengths: list[Short] = Field(max_length=3)
    improvements: list[Short] = Field(min_length=1, max_length=3)
    follow_up_questions: list[Short] = Field(min_length=1, max_length=3)
    improved_script: str = Field(min_length=1, max_length=3000)
    confirm: list[Short] = Field(max_length=6)

    @model_validator(mode="after")
    def limits(self):
        if (
            len(self.improved_script.encode()) > 3000
            or len(self.improved_script.split()) > 400
        ):
            raise ValueError("Rewrite exceeds limit.")
        return self


def measure(text, seconds):
    count = len(text.split())
    return {
        "duration_seconds": round(seconds, 3) if seconds else None,
        "word_count": count,
        "wpm": round(count * 60 / seconds) if seconds else None,
        "filler_count": len(re.findall(r"\b(?:um+|uh+|erm+)\b", text, re.IGNORECASE))
        if seconds
        else None,
        "pause_observations": None,
    }


def aggregate(review, rubric, source, seconds, model):
    text = source or review.transcript
    marks = {m.id: m for m in review.criteria}
    if len(marks) != len(review.criteria) or marks.keys() != {
        c.id for c in rubric.criteria
    }:
        raise ValueError("Wrong criteria")
    warnings = ["Simulated coaching score. Verify the rewrite before using it."]
    weight = points = 0
    for c in rubric.criteria:
        m = marks[c.id]
        if any(q not in text for q in m.evidence):
            warnings.append(f"{c.name}: unsupported quote removed.")
            m.evidence = []
            m.feedback = "Check the transcript and provide an explicit example."
            m.score = None
        if not seconds and (c.audio_only or c.id == "delivery"):
            m.score = None
            m.feedback = "Record audio to assess delivery."
        if m.score is None:
            m.status = "unverified"
        else:
            weight += c.weight
            points += c.weight * m.score
    data = review.model_dump()
    data["transcript"] = text
    if source and review.transcript != source:
        warnings.append("Original pasted transcript retained.")
    if set(re.findall(r"\d+(?:[.,]\d+)*%?", review.improved_script)) - set(
        re.findall(r"\d+(?:[.,]\d+)*%?", text)
    ):
        raise ValueError("Unsupported number in script")
    return dict(
        **data,
        overall_score=int(
            (Decimal(points) / weight).quantize(1, rounding=ROUND_HALF_UP)
        )
        if weight
        else None,
        assessed_weight_pct=weight,
        provisional=weight < 100,
        delivery=measure(text, seconds),
        modality="audio" if seconds else "text",
        model_version=model,
        prompt_version=VERSION,
        rubric_version="v1",
        rubric=rubric.model_dump(),
        warnings=warnings,
        status="complete",
    )


def compare(old, new):
    def observed(data):
        return {m["id"]: m["score"] for m in data["criteria"] if m["score"] is not None}

    a, b = observed(old), observed(new)
    if (
        not a
        or a.keys() != b.keys()
        or any(
            old[k] != new[k]
            for k in (
                "modality",
                "model_version",
                "prompt_version",
                "rubric_version",
                "rubric",
            )
        )
    ):
        return None
    return {
        "previous": old["overall_score"],
        "delta": new["overall_score"] - old["overall_score"],
        "changes": {k: b[k] - a[k] for k in a},
    }
