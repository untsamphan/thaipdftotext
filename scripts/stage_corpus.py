"""Stage the checksum-pinned corpus PDFs from a private ZIP for CI."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from zipfile import BadZipFile, ZipFile

REPO_ROOT = Path(__file__).resolve().parents[1]


def corpus_inputs() -> Iterator[tuple[Path, int, str]]:
    for corpus in ("watsom", "lpteean"):
        golden = REPO_ROOT / ".scratch" / f"{corpus}-encoding-recovery" / "golden-post-recovery.json"
        books = json.loads(golden.read_text(encoding="utf-8"))["books"]
        for name, book in books.items():
            yield Path("pdf", corpus, name), book["input_bytes"], book["input_sha256"]

    manifest = REPO_ROOT / "docs/knowledge/pipeline/teacher-corpus.json"
    for book in json.loads(manifest.read_text(encoding="utf-8"))["books"]:
        verification = book["download_verification"]
        yield Path(".tmp", book["corpus"], book["filename"]), verification["bytes"], verification["sha256"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="ZIP with the corpus paths relative to the checkout root")
    parser.add_argument("--destination", type=Path, default=REPO_ROOT, help="Checkout to stage the PDFs in")
    args = parser.parse_args()

    inputs = list(corpus_inputs())
    try:
        with ZipFile(args.archive) as archive:
            for path, size, checksum in inputs:
                try:
                    member = archive.getinfo(path.as_posix())
                except KeyError:
                    raise SystemExit(f"Missing corpus PDF in archive: {path}") from None
                if member.file_size != size:
                    raise SystemExit(f"Corpus PDF has incorrect size: {path} (expected {size}, got {member.file_size})")
                data = archive.read(member)
                actual = hashlib.sha256(data).hexdigest()
                if actual != checksum:
                    raise SystemExit(f"Corpus PDF SHA-256 mismatch: {path} (expected {checksum}, got {actual})")

                destination = args.destination / path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
    except (OSError, BadZipFile) as error:
        raise SystemExit(f"Could not stage corpus PDFs: {error}") from None
    print(f"Verified and staged {len(inputs)} corpus PDFs.")


if __name__ == "__main__":
    main()
