from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ground_truth.sync.manifest import (
    Manifest,
    ManifestVerificationError,
    build_manifest,
    compute_manifest_hash,
    verify,
)


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_build_manifest_deterministic_and_sorted(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    _write(root / "b.txt", b"bravo")
    _write(root / "a.txt", b"alpha")
    _write(root / "nested" / "z.txt", b"zulu")
    _write(root / "index" / "fts.idx", b"index-bytes")
    _write(root / "kg" / "graph.db", b"kg-bytes")

    m1 = build_manifest(root, pipeline_version="v1")
    m2 = build_manifest(root, pipeline_version="v1")

    assert m1.to_dict() == m2.to_dict()
    assert [e.path for e in m1.files] == ["a.txt", "b.txt", "nested/z.txt"]
    assert [e.path for e in m1.artifacts] == ["index/fts.idx", "kg/graph.db"]
    assert all(a.pipeline_version == "v1" for a in m1.artifacts)
    assert all(a.source_set_hash == m1.source_set_hash for a in m1.artifacts)
    assert m1.manifest_hash == m2.manifest_hash

    # Rebuild after unrelated timestamp change (rewrite same content) is identical.
    _write(root / "a.txt", b"alpha")
    m3 = build_manifest(root, pipeline_version="v1")
    assert m3.manifest_hash == m1.manifest_hash


def test_manifest_json_round_trip(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    _write(root / "doc.txt", b"hello")
    manifest = build_manifest(root)

    text = manifest.to_json()
    loaded = Manifest.from_json(text)

    assert loaded == manifest
    assert loaded.to_dict() == manifest.to_dict()
    verify(loaded)


def test_verify_rejects_tampered_file_hash(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    _write(root / "doc.txt", b"hello")
    manifest = build_manifest(root)
    data = manifest.to_dict()
    data["files"][0]["sha256"] = "0" * 64

    tampered = Manifest.from_dict(data)
    with pytest.raises(ManifestVerificationError):
        verify(tampered)


def test_verify_rejects_tampered_manifest_hash(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    _write(root / "doc.txt", b"hello")
    manifest = build_manifest(root)
    bad = Manifest(
        schema_version=manifest.schema_version,
        files=manifest.files,
        artifacts=manifest.artifacts,
        source_set_hash=manifest.source_set_hash,
        manifest_hash="f" * 64,
    )
    with pytest.raises(ManifestVerificationError, match="manifest_hash mismatch"):
        verify(bad)


def test_verify_rejects_artifact_source_set_mismatch(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    _write(root / "doc.txt", b"hello")
    _write(root / "index" / "fts.idx", b"idx")
    manifest = build_manifest(root)
    data = manifest.to_dict()
    data["artifacts"][0]["source_set_hash"] = "1" * 64
    # keep manifest_hash consistent with the tampered content so the specific check triggers
    from ground_truth.sync.manifest import ArtifactEntry, FileEntry, compute_manifest_hash, compute_source_set_hash

    files = tuple(FileEntry.from_dict(x) for x in data["files"])
    artifacts = tuple(ArtifactEntry.from_dict(x) for x in data["artifacts"])
    data["source_set_hash"] = compute_source_set_hash(files)
    data["manifest_hash"] = compute_manifest_hash(
        schema_version=data["schema_version"],
        source_set_hash=data["source_set_hash"],
        files=files,
        artifacts=artifacts,
    )
    tampered = Manifest.from_dict(data)
    with pytest.raises(ManifestVerificationError, match="source_set_hash"):
        verify(tampered)


def test_build_manifest_ignores_hidden_files(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    _write(root / "visible.txt", b"ok")
    _write(root / ".DS_Store", b"junk")
    _write(root / ".git" / "config", b"nope")

    manifest = build_manifest(root)
    assert [e.path for e in manifest.files] == ["visible.txt"]


def test_empty_snapshot(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    root.mkdir()
    manifest = build_manifest(root)
    assert manifest.files == ()
    assert manifest.artifacts == ()
    verify(manifest)
    loaded = Manifest.from_json(manifest.to_json())
    assert loaded == manifest
