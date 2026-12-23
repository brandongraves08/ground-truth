"""Atomic snapshot apply for Ground Truth replication.

Applying a manifest is generation-based:

1. Verify the manifest.
2. Create a new generation directory under ``<target>/generations/<gen>/``.
3. Fetch and verify every blob (hash + size) before it is considered accepted.
4. Write the manifest into the generation.
5. Atomically flip ``<target>/LAST_GOOD`` to point at the new generation
   (write temp + fsync + os.replace).

On any failure the previous LAST_GOOD and its generation remain intact. A
partial/incomplete generation is never referenced by LAST_GOOD; it is marked
with a ``.incomplete`` sentinel and removed on a best-effort basis.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .manifest import Manifest, ManifestVerificationError, verify
from .transfer import BlobChannel, HashMismatch, TransferError, receive_blob

LAST_GOOD_NAME = "LAST_GOOD"
GENERATIONS_DIRNAME = "generations"
MANIFEST_NAME = "manifest.json"
INCOMPLETE_MARKER = ".incomplete"


class ApplyError(RuntimeError):
    """Base apply error."""


class ApplyVerificationError(ApplyError):
    """Raised when verification fails during apply."""


@dataclass(frozen=True, slots=True)
class ApplyResult:
    generation_id: str
    generation_path: Path
    last_good_path: Path
    file_count: int
    artifact_count: int


def _fsync_path(path: Path) -> None:
    fd = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{os.urandom(4).hex()}")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
        # fsync directory for durability of the rename.
        try:
            _fsync_path(path.parent)
        except OSError:
            # Some platforms/filesystems may not support directory fsync; the
            # atomic rename still provides the ordering guarantee we rely on.
            pass
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _read_last_good(target: Path) -> str | None:
    pointer = target / LAST_GOOD_NAME
    if not pointer.exists():
        return None
    value = pointer.read_text(encoding="utf-8").strip()
    return value or None


def _generation_id_for(manifest: Manifest) -> str:
    # Deterministic and content-addressed: reapplying the same manifest maps to
    # the same generation id, which makes the operation idempotent.
    return manifest.manifest_hash


def _safe_rmtree(path: Path) -> None:
    # Best-effort cleanup. Failure to remove a partial generation must not affect
    # the last-good pointer or previously committed generations.
    if not path.exists():
        return
    try:
        shutil.rmtree(path)
        return
    except FileNotFoundError:
        return
    except OSError:
        pass
    # Fallback: move out of the way so callers can proceed. The moved-aside
    # directory is clearly marked as trash and never referenced by LAST_GOOD.
    try:
        trash = path.with_name(f".trash-{path.name}-{os.getpid()}-{os.urandom(4).hex()}")
        os.replace(str(path), str(trash))
        try:
            shutil.rmtree(trash)
        except OSError:
            pass
    except OSError:
        # Last resort: leave in place (may be marked incomplete).
        return


def _list_entries(manifest: Manifest):
    # Apply files first, then artifacts. Order is deterministic.
    for entry in manifest.files:
        yield entry, False
    for entry in manifest.artifacts:
        yield entry, True


def apply_snapshot(
    manifest: Manifest,
    blob_source: BlobChannel | Callable[[str], bytes],
    target: Path,
    *,
    verify_manifest: bool = True,
) -> str:
    """Apply *manifest* atomically and return the generation id.

    *blob_source* is either a BlobChannel or a callable taking a hash and
    returning bytes. Every blob is verified (sha256 and size) on receipt.

    The function is idempotent for the same manifest: it returns the existing
    generation id when LAST_GOOD already points at a complete, verified
    generation for that manifest.
    """
    target = Path(target)
    generations_dir = target / generations_dirname()
    generations_dir.mkdir(parents=True, exist_ok=True)

    if verify_manifest:
        try:
            verify(manifest)
        except ManifestVerificationError as e:
            raise ApplyVerificationError(str(e)) from e

    generation_id = _generation_id_for(manifest)
    generation_dir = generations_dir / generation_id
    manifest_path = generation_dir / MANIFEST_NAME
    last_good_path = target / LAST_GOOD_NAME

    # Idempotent reapply: if LAST_GOOD already points at this generation and the
    # generation is complete, do not disturb it.
    if _read_last_good(target) == generation_id and manifest_path.exists():
        if not (generation_dir / INCOMPLETE_MARKER).exists():
            existing = Manifest.from_json(manifest_path.read_text(encoding="utf-8"))
            if existing.manifest_hash == manifest.manifest_hash:
                verify(existing)  # confirms on-disk manifest is not corrupt
                return generation_id

    # A stale partial directory for the same generation id must never be reused.
    if generation_dir.exists():
        _safe_rmtree(generation_dir)

    tmp_dir = generations_dir / f".tmp-{generation_id}-{os.getpid()}-{os.urandom(4).hex()}"
    marker = tmp_dir / INCOMPLETE_MARKER

    def _fetch(blob_hash: str, *, expected_size: int) -> bytes:
        if isinstance(blob_source, BlobChannel):
            return receive_blob(blob_source, blob_hash, expected_size=expected_size)
        if callable(blob_source):
            # Wrap callable through a tiny adapter so we still verify.
            class _CallableChannel:
                def request_blob(self, h: str) -> bytes:
                    return blob_source(h)

            return receive_blob(_CallableChannel(), blob_hash, expected_size=expected_size)
        raise ApplyError(f"unsupported blob_source type: {type(blob_source).__name__}")

    try:
        tmp_dir.mkdir(parents=True, exist_ok=False)
        marker.write_text("incomplete\n", encoding="utf-8")

        # Fetch + verify + write every entry. Verify before writing into place.
        seen_hashes: dict[str, Path] = {}
        for entry, _is_artifact in _list_entries(manifest):
            dest = tmp_dir / entry.path
            dest.parent.mkdir(parents=True, exist_ok=True)

            # If multiple paths share identical content, reuse verified bytes.
            if entry.sha256 in seen_hashes:
                data = seen_hashes[entry.sha256].read_bytes()
            else:
                try:
                    data = _fetch(entry.sha256, expected_size=entry.size)
                except HashMismatch:
                    raise
                except TransferError as e:
                    raise ApplyError(f"failed to fetch blob {entry.sha256} for {entry.path}: {e}") from e
                except Exception as e:
                    raise ApplyError(
                        f"failed to fetch blob {entry.sha256} for {entry.path}: {e}"
                    ) from e

            # Enforce manifest-declared size as well as hash.
            if len(data) != entry.size:
                raise ApplyVerificationError(
                    f"size mismatch for {entry.path}: manifest {entry.size}, got {len(data)}"
                )
            # receive_blob already checked hash when we fetched; double-check when
            # we reused bytes from another path to keep the guarantee local.
            from .transfer import sha256_bytes

            actual = sha256_bytes(data)
            if actual != entry.sha256:
                raise ApplyVerificationError(
                    f"hash mismatch for {entry.path}: expected {entry.sha256}, got {actual}"
                )

            # Write atomically within the generation.
            part = dest.with_name(f".{dest.name}.part")
            with part.open("wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(str(part), str(dest))
            seen_hashes.setdefault(entry.sha256, dest)

        # Write manifest last inside the generation, then mark complete.
        _atomic_write_text(tmp_dir / MANIFEST_NAME, manifest.to_json())
        if marker.exists():
            marker.unlink()

        # Move complete generation into place, then flip LAST_GOOD.
        if generation_dir.exists():
            _safe_rmtree(generation_dir)
        try:
            os.replace(str(tmp_dir), str(generation_dir))
        except OSError:
            # If a non-empty directory blocks replace (leftover), move it aside.
            if generation_dir.exists():
                _safe_rmtree(generation_dir)
            os.replace(str(tmp_dir), str(generation_dir))
        try:
            _fsync_path(generations_dir)
        except OSError:
            pass

        _atomic_write_text(last_good_path, generation_id + "\n")

        # Post-flip sanity check: LAST_GOOD must reference a complete generation.
        current = _read_last_good(target)
        if current != generation_id:
            raise ApplyError("LAST_GOOD flip did not take effect")
        if not (generations_dir / current / MANIFEST_NAME).exists():
            raise ApplyError("LAST_GOOD points at incomplete generation")

        return generation_id
    except (ApplyError, ApplyVerificationError, HashMismatch, ManifestVerificationError):
        _safe_rmtree(tmp_dir)
        raise
    except Exception as e:
        _safe_rmtree(tmp_dir)
        raise ApplyError(f"snapshot apply failed: {e}") from e


def generations_dirname() -> str:
    return GENERATIONS_DIRNAME


def read_last_good_manifest(target: Path) -> Manifest | None:
    """Load the manifest referenced by LAST_GOOD, or None if unset."""
    target = Path(target)
    gen = _read_last_good(target)
    if gen is None:
        return None
    manifest_path = target / GENERATIONS_DIRNAME / gen / MANIFEST_NAME
    if not manifest_path.exists():
        return None
    return Manifest.from_json(manifest_path.read_text(encoding="utf-8"))


__all__ = [
    "ApplyError",
    "ApplyResult",
    "ApplyVerificationError",
    "GENERATIONS_DIRNAME",
    "LAST_GOOD_NAME",
    "MANIFEST_NAME",
    "apply_snapshot",
    "read_last_good_manifest",
]
