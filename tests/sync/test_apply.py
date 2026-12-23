from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.sync.apply import (
    LAST_GOOD_NAME,
    ApplyError,
    apply_snapshot,
    read_last_good_manifest,
)
from ground_truth.sync.manifest import Manifest, ManifestVerificationError, build_manifest, verify
from ground_truth.sync.transfer import HashMismatch, InMemoryBlobChannel, receive_blob, sha256_bytes


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _snapshot_root(tmp_path: Path) -> Path:
    root = tmp_path / "src"
    _write(root / "docs" / "a.txt", b"alpha")
    _write(root / "docs" / "b.txt", b"bravo")
    _write(root / "index" / "fts.idx", b"index-v1")
    return root


def _channel_for_manifest(manifest: Manifest, root: Path) -> InMemoryBlobChannel:
    channel = InMemoryBlobChannel()
    for entry in list(manifest.files) + list(manifest.artifacts):
        channel.put((root / entry.path).read_bytes())
    return channel


def test_round_trip_apply_and_last_good(tmp_path: Path) -> None:
    root = _snapshot_root(tmp_path)
    manifest = build_manifest(root)
    channel = _channel_for_manifest(manifest, root)
    target = tmp_path / "target"

    gen_id = apply_snapshot(manifest, channel, target)

    last_good = target / LAST_GOOD_NAME
    assert last_good.exists()
    assert last_good.read_text(encoding="utf-8").strip() == gen_id
    gen_dir = target / "generations" / gen_id
    assert (gen_dir / "docs" / "a.txt").read_bytes() == b"alpha"
    assert (gen_dir / "docs" / "b.txt").read_bytes() == b"bravo"
    assert (gen_dir / "index" / "fts.idx").read_bytes() == b"index-v1"
    applied_manifest = Manifest.from_json((gen_dir / "manifest.json").read_text(encoding="utf-8"))
    assert applied_manifest.manifest_hash == manifest.manifest_hash
    verify(applied_manifest)
    assert read_last_good_manifest(target) == applied_manifest


def test_transfer_receive_blob_verifies_hash() -> None:
    channel = InMemoryBlobChannel()
    digest = channel.put(b"hello")
    assert receive_blob(channel, digest, expected_size=5) == b"hello"

    bad = InMemoryBlobChannel({digest: b"tampered"})
    with pytest.raises(HashMismatch):
        receive_blob(bad, digest, expected_size=5)


def test_corrupted_blob_leaves_last_good_unchanged(tmp_path: Path) -> None:
    root = _snapshot_root(tmp_path)
    manifest = build_manifest(root)
    good_channel = _channel_for_manifest(manifest, root)
    target = tmp_path / "target"
    first_gen = apply_snapshot(manifest, good_channel, target)

    # Build a new manifest with different content so it targets a new generation.
    _write(root / "docs" / "c.txt", b"charlie")
    manifest2 = build_manifest(root)
    bad_channel = _channel_for_manifest(manifest2, root)
    # Corrupt one blob but keep the key the same (simulates tampered transfer).
    target_entry = manifest2.files[-1]
    bad_channel._blobs[target_entry.sha256] = b"NOT THE RIGHT CONTENT"

    with pytest.raises(HashMismatch):
        apply_snapshot(manifest2, bad_channel, target)

    assert (target / LAST_GOOD_NAME).read_text(encoding="utf-8").strip() == first_gen
    assert (target / "generations" / first_gen / "docs" / "a.txt").read_bytes() == b"alpha"
    # New generation must not become LAST_GOOD.
    assert read_last_good_manifest(target).manifest_hash == manifest.manifest_hash


def test_missing_blob_leaves_last_good_unchanged(tmp_path: Path) -> None:
    root = _snapshot_root(tmp_path)
    manifest = build_manifest(root)
    good_channel = _channel_for_manifest(manifest, root)
    target = tmp_path / "target"
    first_gen = apply_snapshot(manifest, good_channel, target)

    _write(root / "docs" / "c.txt", b"charlie")
    manifest2 = build_manifest(root)
    bad_channel = _channel_for_manifest(manifest2, root)
    # Remove one blob.
    missing = manifest2.files[0].sha256
    del bad_channel._blobs[missing]

    with pytest.raises(ApplyError, match="failed to fetch blob"):
        apply_snapshot(manifest2, bad_channel, target)

    assert (target / LAST_GOOD_NAME).read_text(encoding="utf-8").strip() == first_gen
    assert read_last_good_manifest(target).manifest_hash == manifest.manifest_hash


def test_interrupted_apply_leaves_old_generation_readable(tmp_path: Path) -> None:
    root = _snapshot_root(tmp_path)
    manifest = build_manifest(root)
    channel = _channel_for_manifest(manifest, root)
    target = tmp_path / "target"
    first_gen = apply_snapshot(manifest, channel, target)

    # Create a new manifest.
    _write(root / "docs" / "c.txt", b"charlie")
    manifest2 = build_manifest(root)
    channel2 = _channel_for_manifest(manifest2, root)

    real_put = InMemoryBlobChannel.put

    class Boom(Exception):
        pass

    # Fail mid-way by raising during blob fetch for the last file.
    calls = {"n": 0}

    def flaky_request(blob_hash: str) -> bytes:
        calls["n"] += 1
        if calls["n"] >= 2:
            raise Boom("simulated interruption")
        return channel2.request_blob(blob_hash)

    class FlakyChannel:
        def request_blob(self, blob_hash: str) -> bytes:
            return flaky_request(blob_hash)

    with pytest.raises(ApplyError, match="simulated interruption"):
        apply_snapshot(manifest2, FlakyChannel(), target)

    # Old generation remains readable.
    assert (target / LAST_GOOD_NAME).read_text(encoding="utf-8").strip() == first_gen
    assert (target / "generations" / first_gen / "docs" / "a.txt").read_bytes() == b"alpha"
    assert read_last_good_manifest(target).manifest_hash == manifest.manifest_hash

    # No incomplete tmp dir is referenced; tmp dirs may be cleaned or left but
    # must not be pointed to by LAST_GOOD.
    last = (target / LAST_GOOD_NAME).read_text(encoding="utf-8").strip()
    assert not (target / "generations" / last / ".incomplete").exists()


def test_atomic_flip_only_after_verify(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = _snapshot_root(tmp_path)
    manifest = build_manifest(root)
    channel = _channel_for_manifest(manifest, root)
    target = tmp_path / "target"

    original_replace = os.replace
    seen: list[tuple[str, str]] = []

    def tracking_replace(src: str, dst: str) -> None:
        seen.append((src, dst))
        # At the moment LAST_GOOD is flipped, the generation manifest must exist
        # and the generation must be complete.
        if dst.endswith(LAST_GOOD_NAME):
            gen_id = Path(src).read_text(encoding="utf-8").strip()
            gen_dir = target / "generations" / gen_id
            assert (gen_dir / "manifest.json").exists()
            assert not (gen_dir / ".incomplete").exists()
            # Every declared file must exist.
            m = Manifest.from_json((gen_dir / "manifest.json").read_text(encoding="utf-8"))
            for entry in list(m.files) + list(m.artifacts):
                p = gen_dir / entry.path
                assert p.exists()
                assert sha256_bytes(p.read_bytes()) == entry.sha256
        return original_replace(src, dst)

    monkeypatch.setattr(os, "replace", tracking_replace)
    gen_id = apply_snapshot(manifest, channel, target)

    assert any(dst.endswith(LAST_GOOD_NAME) for _src, dst in seen)
    assert (target / LAST_GOOD_NAME).read_text(encoding="utf-8").strip() == gen_id


def test_idempotent_reapply(tmp_path: Path) -> None:
    root = _snapshot_root(tmp_path)
    manifest = build_manifest(root)
    channel = _channel_for_manifest(manifest, root)
    target = tmp_path / "target"

    gen1 = apply_snapshot(manifest, channel, target)
    mtime = (target / LAST_GOOD_NAME).stat().st_mtime_ns

    gen2 = apply_snapshot(manifest, channel, target)
    mtime2 = (target / LAST_GOOD_NAME).stat().st_mtime_ns

    assert gen1 == gen2
    # Second apply should be a no-op (no LAST_GOOD rewrite).
    assert mtime2 == mtime
    # Only one generation directory for this manifest.
    gens = [p for p in (target / "generations").iterdir() if not p.name.startswith(".tmp-")]
    assert [p.name for p in gens] == [gen1]


def test_empty_snapshot_apply(tmp_path: Path) -> None:
    root = tmp_path / "src"
    root.mkdir()
    manifest = build_manifest(root)
    channel = InMemoryBlobChannel()
    target = tmp_path / "target"

    gen_id = apply_snapshot(manifest, channel, target)

    assert (target / LAST_GOOD_NAME).read_text(encoding="utf-8").strip() == gen_id
    applied = read_last_good_manifest(target)
    assert applied is not None
    assert applied.files == ()
    assert applied.artifacts == ()


def test_tampered_manifest_rejected_before_apply(tmp_path: Path) -> None:
    root = _snapshot_root(tmp_path)
    manifest = build_manifest(root)
    channel = _channel_for_manifest(manifest, root)
    target = tmp_path / "target"

    # Tamper manifest hash.
    bad = Manifest(
        schema_version=manifest.schema_version,
        files=manifest.files,
        artifacts=manifest.artifacts,
        source_set_hash=manifest.source_set_hash,
        manifest_hash="0" * 64,
    )
    with pytest.raises(Exception) as exc:
        apply_snapshot(bad, channel, target)
    assert exc.type.__name__ in {"ApplyVerificationError", "ManifestVerificationError"}
    assert not (target / LAST_GOOD_NAME).exists()


def test_size_mismatch_rejected(tmp_path: Path) -> None:
    root = _snapshot_root(tmp_path)
    manifest = build_manifest(root)
    # build a channel with wrong-sized bytes but we can't make same hash; instead
    # force size mismatch by tampering manifest size while keeping hash consistent
    # is impossible to verify, so test via direct receive path: corrupt size arg.
    channel = _channel_for_manifest(manifest, root)
    entry = manifest.files[0]
    with pytest.raises(HashMismatch, match="size mismatch"):
        receive_blob(channel, entry.sha256, expected_size=entry.size + 1)
