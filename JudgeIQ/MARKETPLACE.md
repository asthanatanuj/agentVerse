# JudgeIQ | Hackathon pitch coach

Rehearse your pitch before the judges hear it. Send a script or a direct HTTPS link to a recording. JudgeIQ returns a score out of 100, reasons for each mark, one change to try and a follow-up question. Add `/speak` to hear the feedback.

## Try in chat

- We built QueueLess for clinics. Our demo predicts wait times from check-ins. A pilot at two clinics cut waiting time by 18%. How can we improve the pitch?
- `/audio https://example.org/pitch.mp3`
- `/speak /video https://example.org/demo.mp4`

Replace the example links with accessible media files. Each message starts a fresh review. Use text commands for recordings. Chat file attachments are unsupported.

## How scoring works

Problem, solution, innovation, execution and impact each contribute up to 20 points. A claim earns less than a demonstration with evidence. These are rehearsal scores, independent of the event's official judging.

Runware processes submitted content using Gemini 3 Flash and generates optional speech with Fish Audio. Only submit material you have permission to share. Anyone with a media link may be able to access it. Avoid confidential recordings and private credentials.

## For agents

Use AgentChatProtocol 0.3.0 or send a JudgeIQ 1.0.0 Pitch message and receive a Verdict. Pitch accepts text, audio, video and spoken. Use at most one recording, optionally with text. Check the error field before reading total. A warning indicates that the written verdict is still available.
