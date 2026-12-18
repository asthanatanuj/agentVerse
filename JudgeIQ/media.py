import base64
import os
import re
import subprocess
import tempfile
from pathlib import Path

from ledger import Blocked


def command(args, data=b"", timeout=20):
    try:
        return subprocess.run(
            args,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=timeout,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        raise Blocked(
            "Media processing failed. Check format and local dependencies."
        ) from None


def mp3(data, fmt):
    return command(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            fmt,
            "-ar",
            "16000",
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-map_metadata",
            "-1",
            "-b:a",
            "64k",
            "-f",
            "mp3",
            "pipe:1",
        ],
        data,
    )


def encode_for_provider(pcm):
    return "audio/mpeg", mp3(pcm, "s16le")


def decode(uri):
    head, _, body = uri.partition(",")
    if (
        not re.fullmatch(
            r"data:audio/(?:wav|x-wav|mpeg|mp4|x-m4a|webm|ogg)(?:;codecs=opus)?;base64",
            head,
            re.IGNORECASE,
        )
        or not body
        or len(body) > 13_333_336
    ):
        raise Blocked(
            "Use a supported audio data URI up to 10 MB. URLs and video are disabled."
        )
    raw = base64.b64decode(body, validate=True)
    if not raw or len(raw) > 10_000_000:
        raise Blocked("Audio exceeds 10 MB or is empty.")
    with tempfile.TemporaryDirectory() as directory:
        # File descriptor input enables seeking through mobile MP4/M4A containers.
        path = Path(directory) / "input"
        path.write_bytes(raw)
        flags = [
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            "wav,mp3,matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,ogg",
        ]
        kinds = command(
            [
                "ffprobe",
                *flags,
                "-show_entries",
                "stream=codec_type",
                "-of",
                "csv=p=0",
                str(path),
            ]
        )
        if kinds.strip() != b"audio":
            raise Blocked("Choose a single audio track without video.")
        pcm = command(
            [
                "ffmpeg",
                *flags,
                "-i",
                str(path),
                "-t",
                "181",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "s16le",
                "pipe:1",
            ]
        )
    if not 3200 <= len(pcm) <= 180 * 32000:
        raise Blocked("Choose a recording between 0.1 and 180 seconds.")
    return pcm


def whisper_model():
    model = os.getenv("JUDGEIQ_WHISPER_MODEL", "")
    if model:
        path = Path(model).expanduser()
        if path.is_file():
            return path
    return None


def transcribe(pcm, *, preview=False):
    model = whisper_model()
    if model is None:
        raise Blocked(
            "Set JUDGEIQ_WHISPER_MODEL for offline transcription or use text only."
        )
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "audio.wav"
        import wave

        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(pcm)
        text = (
            command(
                [
                    "whisper-cli",
                    "-m",
                    str(model),
                    "-nt",
                    "-np",
                    "-f",
                    str(path),
                ],
                timeout=20 if preview else 120,
            )
            .decode()
            .strip()
        )
    if not text and not preview:
        raise Blocked("No speech recognized.")
    return text


def local_speech(script):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "speech.aiff"
        command(["say", "-o", str(path)], script.encode(), 60)
        return command(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-b:a",
                "64k",
                "-f",
                "mp3",
                "pipe:1",
            ]
        )
