"""Fetch fixed, digest-checked MIT model assets during setup; runtime stays offline."""

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
ASSETS = {
    "model.onnx": (
        "onnx/model_quantized.onnx",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    ),
    "tokenizer.json": (
        "tokenizer.json",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
}


def directory() -> Path:
    return Path(os.environ.get("AXI_EMBED_DIR", str(Path.home() / ".cache/axi/e5")))


def download() -> None:
    root = directory()
    root.mkdir(parents=True, exist_ok=True)
    for filename, (remote, expected) in ASSETS.items():
        target = root / filename
        if (
            target.exists()
            and hashlib.file_digest(target.open("rb"), "sha256").hexdigest() == expected
        ):
            continue
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
            tmp = Path(f.name)
        try:
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "3",
                    "--max-time",
                    "300",
                    "-o",
                    str(tmp),
                    f"https://huggingface.co/Xenova/multilingual-e5-small/resolve/{REVISION}/{remote}",
                ],
                check=True,
            )
            with tmp.open("rb") as reader:
                if hashlib.file_digest(reader, "sha256").hexdigest() != expected:
                    raise ValueError("Embedding asset checksum mismatch")
            tmp.chmod(0o644)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    download()
