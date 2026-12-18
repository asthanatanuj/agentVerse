# JudgeIQ — AI Pitch Coach & Mock Judge

Practice with a recording or transcript. Get rubric scores, evidence, targeted revisions, a rehearsal script and a follow-up question. Ask for synthetic example delivery on demand. Compare compatible attempts, including flat or declining scores. All results are simulated coaching. No official judging or guaranteed improvements.

## Integration

Use AgentChatProtocol 0.3.0 for pasted pitches or JudgeIQ 2.0.0 for structured requests. Obtain the address from the operator after registration. The local Python client works before registration. Your speaking coach can display verdict.result.criteria beside the transcript and render verdict.result.comparison for repeat practice.

```python
from judge import Pitch, Verdict, GenerateExampleRequest, GenerateExampleResponse

# Inside your own uAgent handler
pitch = Pitch(text="Students waste hours. We built a demo.")
await ctx.send(address, pitch)

# Inside the handler for Verdict, only after the user requests speech
if not verdict.error:
    await ctx.send(address, GenerateExampleRequest(
        session_id=verdict.session_id, attempt_id=verdict.attempt_id
    ))
```

Example offline response excerpt for the text above.

```json
{"mode":"Offline checklist estimate","total":22,"result":{"assessed_weight_pct":90,"provisional":true,"modality":"text"}}
```

Register handlers for Verdict and GenerateExampleResponse. Match request_id on each reply and check error first. Supply either text or audio, a base64 audio data URI. No links. Optional rubric entries contain id, name, integer weight and audio_only. Weights sum to 100. Default target_seconds is 180. Reuse the sender identity and session_id across attempts. The default limit is three. Narration returns audio as a data:audio/mpeg;base64 URI suitable for an audio player. Use kind="comment" for short feedback. Text-only delivery stays unverified.

Recordings are limited to 180 seconds and 10 MB. Use consented, nonconfidential material. Live evaluation and narration use Runware. Offline mode uses a limited keyword checklist and local speech tools. Sessions expire after 30 minutes of inactivity. Provider retention may differ.
