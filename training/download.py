"""Fetch only the pinned public data shards to a user-selected directory."""
import hashlib
import shutil
import sys
import urllib.request
from pathlib import Path

REVISION = "078d1738a6a67b2ae9136b5635d7bc3b14e31721"
DIGESTS = ['426787e2d739f0bff00813a8d5dec9e3cc8fcc9e13086f9d49ac4d8abd20f27e', 'ea163b7d9114deb1b8c0c16de53ef0e79047fb600634a82e06dd181b670bb9a8', '5614535763409045bb2d88cbe2ca75d63c02a9ee5ea7fdb75929d097f51cd822']


def main(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for i, digest in enumerate(DIGESTS):
        f = folder/f"train-{i:05d}-of-00003.parquet"
        url = f"https://huggingface.co/datasets/Michielo/twitchchat/resolve/{REVISION}/data/{f.name}"
        tmp = f.with_suffix(".partial")
        if not f.exists():
            with urllib.request.urlopen(url, timeout=120) as src, tmp.open("wb") as out:
                shutil.copyfileobj(src, out)
        with (f if f.exists() else tmp).open("rb") as src:
            if hashlib.file_digest(src,"sha256").hexdigest() != digest:
                raise ValueError(f"checksum mismatch for {f}")
        if not f.exists():
            tmp.rename(f)
        print(f.name, "verified")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
