import ast
import json
import os

import pytest

from app import runtime
from app.registry import VERSIONS, Release
from app import upload_state
from services import algorithms as uploads, templates


def test_private_versions():
    directories = set()
    for key, versions in VERSIONS.items():
        for version, release in versions.items():
            assert release.directory not in directories
            directories.add(release.directory)
            assert release.code_path.is_file()
            assert release.directory.parts[-4:] == (*key.split("/"), "versions", version)
            if release.manifest.get("weight"):
                assert release.weight_path.parent == release.directory / "weights"
    assert len(directories) >= 13


def test_private_module_cache_and_working_directory(tmp_path):
    def execute(folder):
        return runtime.run(folder, "image", image="")

    first, second = tmp_path / "first", tmp_path / "second"
    for directory in (first, second):
        directory.mkdir()
        (directory / "helper.py").write_text(f"NAME = {directory.name!r}")
        (directory / "predictor.py").write_text(
            "import os, helper\n"
            "count = 0\n"
            "def predict(image):\n"
            "    global count\n"
            "    count += 1\n"
            "    print('worker log')\n"
            "    return [helper.NAME, os.getpid(), os.getcwd(), count]\n"
        )
    try:
        a, b = execute(first), execute(second)
        assert a[1] != b[1] and os.getpid() not in (a[1], b[1])
        assert a == ["first", a[1], str(first), 1]
        assert b == ["second", b[1], str(second), 1]
        assert execute(first) == [*a[:3], 2]
    finally:
        runtime.stop(first)
        runtime.stop(second)


def test_missing_weight_does_not_run_training(tmp_path):
    release = Release(tmp_path, {"weight": "missing.pt"})
    with pytest.raises(FileNotFoundError):
        release.infer("series")
    assert not list(tmp_path.iterdir())


def test_upload_roundtrip(monkeypatch, tmp_path):
    index = tmp_path / "custom_state.json"
    monkeypatch.setattr(upload_state, "CUSTOM_STATE_PATH", index)
    monkeypatch.setattr(upload_state, "UPLOADS", tmp_path / "uploads")
    task = "image-classification"
    package = templates.build_template_algorithm_zip(task)
    meta = {"org": "tests", "name": "demo", "task": task}
    try:
        algo = uploads.save_custom_algorithm(meta, "template.zip", package, "admin", "admin")
        assert upload_state.load_custom_state()["algorithms"] == [algo]
        assert json.loads(index.read_text())["algorithmIds"] == ["tests/demo"]
        result = uploads.infer_custom_algorithm("tests/demo", "v1.0.0", uploads._make_smoke_image_bytes())
        assert result["classification"]
    finally:
        runtime.close_all()


@pytest.mark.parametrize("org,name,version", [
    ("Admin", "random", "v1"), ("a", "../demo", "v1"), ("a", "b", "v1/../../demo"),
])
def test_invalid_upload_directory(org, name, version):
    with pytest.raises(ValueError):
        upload_state.version_dir(org, name, version)


def test_no_cross_algorithm_imports():
    for versions in VERSIONS.values():
        for release in versions.values():
            for source in release.directory.glob("*.py"):
                tree = ast.parse(source.read_text(encoding="utf8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom):
                        assert not node.level, source
                        names = [node.module]
                    elif isinstance(node, ast.Import):
                        names = [alias.name for alias in node.names]
                    else:
                        continue
                    for name in names:
                        assert not set(name.split(".")).intersection({"algorithms", "algorithm_libs"}), source
