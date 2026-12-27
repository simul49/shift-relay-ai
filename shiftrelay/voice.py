"""Short local recordings, decoded from memory. Never persist raw audio."""

import io
import logging
import re
from importlib.util import find_spec
from threading import Lock

from .config import Settings
from .schemas import Language
from .service import Problem

MAX_BYTES = 8 * 1024 * 1024
MAX_SECONDS = 60
BASE_REVISION = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
BN_REVISION = "743d8fb790570815e3d9b8ec49ea29cf53da0198"
logger = logging.getLogger(__name__)


def verify_script(text: str, language: Language) -> str:
    """Reject recognizable decode failures, without claiming to validate the content."""
    if not text:
        raise Problem("No speech detected. Try again in a quieter place.", 422)
    script = {"bn": r"[\u0980-\u09ff]", "zh": r"[\u3400-\u9fff]", "en": r"[A-Za-z]"}
    if not re.search(script[language], text):
        raise Problem(
            "The transcript doesn't match the selected language. Check the language or type the note.",
            422,
        )
    if re.search(r"(.{1,16})\1{5,}", text):
        raise Problem(
            "The transcript contains repeated fragments. Try a clearer recording or type the note.",
            422,
        )
    return text


def decode(raw: bytes):
    import av
    import numpy as np

    if len(raw) > MAX_BYTES:
        raise Problem("Use a recording under 8 MB.", 413)
    try:
        with av.open(io.BytesIO(raw), mode="r", options={"protocol_whitelist": "file,pipe"}) as src:
            if not src.streams.audio:
                raise Problem("No audio track was found.", 422)
            audio = src.streams.audio[0]
            resampler = av.AudioResampler(format="flt", layout="mono", rate=16_000)
            frames, length = [], 0
            for block in src.decode(audio):
                for frame in resampler.resample(block):
                    length += frame.samples
                    if length > (MAX_SECONDS + 0.25) * 16_000:
                        raise Problem("Limit the recording to 60 seconds.", 413)
                    frames.append(frame.to_ndarray().ravel())
            for frame in resampler.resample(None):
                frames.append(frame.to_ndarray().ravel())
    except (av.error.FFmpegError, ValueError, OSError) as exc:
        raise Problem("Could not read the audio. Try WAV, MP3, M4A or WebM.", 422) from exc
    if not frames or length < 4000:
        raise Problem("No speech found. Record a longer note.", 422)
    return np.concatenate(frames)


class Speech:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.available = bool(settings.voice and find_spec("faster_whisper"))
        self.models = {}
        self.lock = Lock()

    def transcribe(self, raw: bytes, language: Language) -> str:
        if not self.available:
            raise Problem("Voice is off. Install the voice extra and set RELAY_VOICE=true.", 503)
        with self.lock:
            audio = decode(raw)
            slot = "bangla" if language == "bn" else "general"
            if slot not in self.models:
                try:
                    from faster_whisper import WhisperModel

                    selected = self.settings.whisper_model
                    if slot == "bangla":
                        directory = self.settings.model_dir / "bangla"
                        if not (directory / "tokenizer.json").is_file():
                            raise FileNotFoundError("Bangla speech files are missing.")
                        selected = str(directory)
                    self.models[slot] = WhisperModel(
                        selected,
                        device="cpu",
                        compute_type="int8",
                        download_root=str(self.settings.model_dir),
                        local_files_only=True,
                        revision=BASE_REVISION if selected == "base" else None,
                    )
                except Exception as exc:
                    logger.warning("The configured local Whisper model could not load.")
                    raise Problem(
                        "Download the local Whisper model first. See the voice setup guide.", 503
                    ) from exc
            try:
                segments, _ = self.models[slot].transcribe(
                    audio,
                    language=language,
                    beam_size=3,
                    vad_filter=True,
                    condition_on_previous_text=False,
                )
                text = "".join(segment.text for segment in segments).strip()
            except Exception as exc:
                raise Problem(
                    "Transcription failed. Try a shorter, clearer recording.", 422
                ) from exc
            return verify_script(text, language)
