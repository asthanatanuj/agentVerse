"""WAV adapter for the hosted runtime, which does not ship FFmpeg or Whisper."""

import base64
import io
import wave

from ledger import Blocked


def decode(uri):
    header, _, payload = uri.partition(",")
    if header != "data:audio/wav;base64" or len(payload) > 1_400_000:
        raise Blocked("Hosted audio accepts a 16 kHz mono PCM WAV up to 30 seconds.")
    try:
        with wave.open(io.BytesIO(base64.b64decode(payload, validate=True))) as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (
                16000,
                1,
                2,
            ):
                raise ValueError
            if not 1600 <= wav.getnframes() <= 480000:
                raise ValueError
            pcm = wav.readframes(wav.getnframes())
            if len(pcm) != wav.getnframes() * 2:
                raise ValueError
            return pcm
    except (wave.Error, EOFError, ValueError):
        raise Blocked(
            "Use an intact 16-bit mono 16 kHz PCM WAV up to 30 seconds."
        ) from None


def encode_for_provider(pcm):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(pcm)
    return "audio/wav", buffer.getvalue()


def transcribe(pcm):
    raise Blocked(
        "Hosted audio transcription requires Runware. Send text for the free checklist."
    )


def local_speech(script):
    raise Blocked("Hosted speech requires a Runware review first.")
