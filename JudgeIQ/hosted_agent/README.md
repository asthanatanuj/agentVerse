# JudgeIQ · AI Pitch Coach and Mock Judge

Practice a hackathon pitch and get simulated rubric scores, evidence, specific fixes, and a revised script. JudgeIQ assesses implementation, clarity, innovation, persuasion, delivery and coverage. Text delivery is unverified.

In ASI:One, send `@judgeiq Start practice`. Open your private practice link, record a pitch on the website, and click **Evaluate pitch**. Return to the same ASI:One account and send the exact `results CODE` command from the link message. JudgeIQ reads the saved result. You can record another attempt on the website to compare progress. Use `Review text:` for a separate Runware text review. Use synthetic or cleared material.

Structured clients can send a JudgeIQ 2.0.0 Pitch with text or a base64 WAV recording (16-bit mono PCM, 16 kHz, up to 30 seconds). Read the Verdict, then request GenerateExampleRequest with its session and attempt IDs to receive synthetic MP3. The same sender must make both requests. External URLs are disabled. The browser app runs separately and supports longer recordings and local captions.
