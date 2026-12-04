"""Download the offline Vosk speech model into models/vosk (one time, ~40 MB).

    python scripts/download_models.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "models" / "vosk"
NAME = "vosk-model-small-en-us-0.15"
URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"


def _progress(blocks: int, block_size: int, total: int) -> None:
    if total > 0:
        done = min(blocks * block_size, total)
        sys.stdout.write(f"\r  {done / 1e6:5.1f} / {total / 1e6:.1f} MB")
        sys.stdout.flush()


def main() -> None:
    if (TARGET / "am").is_dir():
        print(f"Vosk model already present at {TARGET}")
        return
    print(f"Downloading {NAME} ...")
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / f"{NAME}.zip"
        urllib.request.urlretrieve(URL, archive, _progress)
        print("\n  extracting ...")
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        TARGET.parent.mkdir(parents=True, exist_ok=True)
        for item in (Path(tmp) / NAME).iterdir():
            dest = TARGET / item.name
            TARGET.mkdir(exist_ok=True)
            if dest.exists():
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            shutil.move(str(item), dest)
    print(f"Done: {TARGET}")


if __name__ == "__main__":
    main()
