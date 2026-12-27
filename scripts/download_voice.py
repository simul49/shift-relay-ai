"""Provision local speech recognition once, without sending any recordings."""

import json
import os
import shutil
from pathlib import Path

from shiftrelay.config import Settings
from shiftrelay.voice import BASE_REVISION, BN_REVISION

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HOME", str(Path(".data/hf").resolve()))


def main():
    from faster_whisper.utils import download_model
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    settings = Settings()
    folder = settings.model_dir
    folder.mkdir(parents=True, exist_ok=True)

    def cached(name: str, revision=None):
        if Path(name).is_dir():
            return Path(name)
        kwargs = {"cache_dir": str(folder), "revision": revision}
        try:
            path = Path(download_model(name, local_files_only=True, **kwargs))
            if all((path / f).is_file() for f in ("model.bin", "tokenizer.json", "config.json")):
                return path
        except LocalEntryNotFoundError:
            pass
        print(f"Downloading Whisper {name}…", flush=True)
        return Path(download_model(name, **kwargs))

    base = cached("base", BASE_REVISION)
    if settings.whisper_model != "base":
        cached(settings.whisper_model)
    bn = folder / "bangla"
    required = [
        "config.json",
        "model.bin",
        "vocabulary.json",
        "preprocessor_config.json",
        "README.md",
    ]
    stamp = bn / ".revision"
    if not (
        stamp.is_file()
        and stamp.read_text().strip() == BN_REVISION
        and all((bn / name).is_file() for name in required)
    ):
        print("Downloading Whisper small for Bangla…", flush=True)
        snapshot_download(
            "livli/whisper-small-bn-ct2",
            revision=BN_REVISION,
            local_dir=bn,
            allow_patterns=required,
            token=False,
        )
    # This conversion omits tokenizer.json. Its multilingual vocabulary shares
    # every token ID with Whisper base, including the old Hebrew language alias.
    base_tokens = (base / "vocabulary.txt").read_text(encoding="utf-8").splitlines()
    bn_tokens = json.loads((bn / "vocabulary.json").read_text(encoding="utf-8"))
    if base_tokens != ["<|he|>" if item == "<|iw|>" else item for item in bn_tokens]:
        raise ValueError("Unexpected Bangla vocabulary. Cannot share the base tokenizer.")
    shutil.copyfile(base / "tokenizer.json", bn / "tokenizer.json")
    stamp.write_text(BN_REVISION + "\n")
    print(f"English, Mandarin and Bangla speech files are ready in {folder.resolve()}")


if __name__ == "__main__":
    main()
