"""Deterministic coaching decisions over completed JudgeIQ evaluations."""

from typing import Literal, TypedDict


class Coaching(TypedDict):
    status: Literal[
        "awaiting_recording", "evaluating", "coaching", "goal_met", "paused", "blocked"
    ]
    action: str
    criterion_id: str | None
    weakness: str | None
    reason: str
    evidence: list[str]
    exercise: str
    success_condition: str
    goal: dict
    current_score: int | None
    latest_attempt: str | None
    baseline: str | None
    weakest_criteria: list[str]
    prior_action: str | None
    change: dict | None
    attempts_remaining: int
    variation: int


DEFAULT_TARGET = 85
EXERCISES = {
    "technical": "Rehearse a 20-second explanation with one input, the mechanism that handles it, and the output.",
    "clarity": "Open with one specific user and their problem. State your solution in the next sentence.",
    "innovation": "Name one existing workaround and demonstrate one concrete difference in your approach.",
    "persuasion": "Connect one user benefit to a verified result or a test you can actually run.",
    "delivery": "Record the same two sentences twice. Pause after the first claim and compare the playback.",
    "coverage": "Rehearse three sentences in order: problem, demo, and outcome.",
}
VARIANTS = (
    "Isolate this criterion. Record a 20-second version with one concrete example, then play it back and remove a vague claim.",
    "Write a one-sentence claim and one observable piece of support for it. Say them together once, then keep both in the next recording.",
)


def choose_next_action(
    evaluation=None, previous=None, *, target=DEFAULT_TARGET, remaining=3
):
    result: Coaching = {
        "status": "awaiting_recording",
        "action": "record",
        "criterion_id": None,
        "weakness": None,
        "reason": "Record a pitch to establish your baseline.",
        "evidence": [],
        "exercise": "Give your current pitch once at a comfortable pace.",
        "success_condition": "Submit an audible recording for assessment.",
        "goal": {"target": target},
        "current_score": None,
        "latest_attempt": None,
        "baseline": None,
        "weakest_criteria": [],
        "prior_action": None,
        "change": None,
        "attempts_remaining": remaining,
        "variation": 0,
    }
    if evaluation is None:
        return result

    marks = {mark["id"]: mark for mark in evaluation["criteria"]}
    criteria = {
        criterion["id"]: criterion for criterion in evaluation["rubric"]["criteria"]
    }
    assessed = {
        key
        for key, mark in marks.items()
        if mark["score"] is not None
        and mark["status"] == "assessed"
        and mark["evidence"]
    }
    ranked = sorted(
        assessed,
        key=lambda key: (-criteria[key]["weight"] * (100 - marks[key]["score"]), key),
    )
    difference = evaluation.get("comparison") if previous else None
    prior = (previous.get("coaching") or {}) if previous else {}
    previous_focus = prior.get("criterion_id")
    result.update(
        current_score=evaluation["overall_score"],
        latest_attempt=evaluation.get("attempt_id"),
        baseline=previous.get("attempt_id")
        if difference is not None
        else evaluation.get("attempt_id"),
        weakest_criteria=ranked,
        weakness=criteria[ranked[0]]["name"] if ranked else None,
        prior_action=prior.get("exercise"),
        change=difference,
    )
    if (
        len(assessed) == len(criteria)
        and evaluation["assessed_weight_pct"] == 100
        and not evaluation["provisional"]
        and evaluation["overall_score"] is not None
        and evaluation["overall_score"] >= target
    ):
        result.update(
            status="goal_met",
            action="finish",
            reason=f"All criteria were assessed and the score reached your target of {target}.",
            exercise="",
            success_condition="",
        )
        return result

    missing = sorted(
        set(criteria) - assessed, key=lambda key: (-criteria[key]["weight"], key)
    )
    if missing or evaluation["overall_score"] is None:
        audio_missing = next(
            (
                key
                for key in missing
                if criteria[key].get("audio_only") or key == "delivery"
            ),
            None,
        )
        key = (
            audio_missing
            if evaluation["modality"] == "text" and audio_missing
            else missing[0]
            if missing
            else None
        )
        label = criteria[key]["name"] if key else "the rubric"
        needs_audio = (
            key == audio_missing
            and key is not None
            and evaluation["modality"] == "text"
        )
        result.update(
            status="coaching",
            action="request_input",
            criterion_id=key,
            reason=f"{label} is unverified. The available score cannot establish the full goal.",
            exercise="Record the pitch with the microphone so delivery can be assessed."
            if needs_audio
            else f"Add one specific, verifiable example that addresses {label}.",
            success_condition=f"Provide enough evidence to assess {label}.",
        )
    else:
        key = ranked[0]
        mark = marks[key]
        label = criteria[key]["name"]
        variation = 0
        reason = f"{label} has the largest weighted scoring gap."
        if difference is not None and previous_focus in difference["changes"]:
            delta = difference["changes"][previous_focus]
            previous_name = criteria[previous_focus]["name"]
            if delta >= 5:
                reason = f"{previous_name} rose {delta} points. {label} now has the largest weighted gap."
            elif previous_focus == key:
                variation = int(prior.get("variation", 0)) % len(VARIANTS) + 1
                detail = (
                    f"fell {abs(delta)} points"
                    if delta < 0
                    else "was unchanged"
                    if delta == 0
                    else f"rose {delta} points, below the 5-point threshold"
                )
                reason = f"{previous_name} {detail}. Try a different exercise."
            else:
                detail = (
                    f"fell {abs(delta)} points"
                    if delta < 0
                    else "was unchanged"
                    if delta == 0
                    else f"rose {delta} points, below the 5-point threshold"
                )
                reason = f"{previous_name} {detail}. The largest weighted gap is now {label}."
        exercise = (
            f"{label}: {VARIANTS[variation - 1]}"
            if variation
            else EXERCISES.get(
                key,
                f"Rehearse a 20-second segment that demonstrates {label} with one concrete example.",
            )
        )
        result.update(
            status="coaching",
            action="practice",
            criterion_id=key,
            reason=reason,
            evidence=mark["evidence"],
            exercise=exercise,
            variation=variation,
            success_condition=f"Address this feedback: {mark['feedback']} Aim for {min(100, mark['score'] + 5)}/100 on {label}.",
        )
    if previous and difference is None:
        result["reason"] = (
            "This attempt establishes a separate baseline. " + result["reason"]
        )
    if remaining <= 0:
        result.update(
            status="blocked",
            action="stop",
            reason="No attempts remain in this session. " + result["reason"],
        )
    return result


def summary(plan):
    score = (
        "unverified" if plan["current_score"] is None else str(plan["current_score"])
    )
    lines = [
        f"Coaching · {score}/100 · target {plan['goal']['target']} · {plan['attempts_remaining']} attempts left"
    ]
    if plan["change"]:
        lines.append(f"Comparable score change: {plan['change']['delta']:+d}")
    lines.append(plan["reason"])
    if plan["status"] == "coaching":
        lines.extend([plan["exercise"], plan["success_condition"]])
    return "\n\n".join(lines)
