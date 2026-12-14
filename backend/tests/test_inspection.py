import io
import json
import tarfile
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import server
from app import upload_state
from services import deliveries, inspection


def archives():
    white, black = io.BytesIO(), io.BytesIO()
    with zipfile.ZipFile(white, "w") as z:
        z.writestr("private.py", "raise RuntimeError('private-test-marker')")
    with tarfile.open(fileobj=black, mode="w") as archive:
        payload = b'[{"Config":"cfg","Layers":["layer"]}]'
        entry = tarfile.TarInfo("manifest.json")
        entry.size = len(payload)
        archive.addfile(entry, io.BytesIO(payload))
    return {"white": ("test.zip", white.getvalue()), "black": ("test.tar", black.getvalue())}


@pytest.mark.parametrize("mode", ["white", "black", "dual"])
def test_private_delivery(mode, tmp_path, monkeypatch):
    monkeypatch.setattr(deliveries, "PRIVATE", tmp_path / "vault")
    monkeypatch.setattr(upload_state, "CUSTOM_STATE_PATH", tmp_path / "index.json")
    monkeypatch.setattr(upload_state, "UPLOADS", tmp_path / "public")
    client = TestClient(server.app)
    meta = dict(org="test", name="meter", version="v1.0.0", task="ocr", business="inspection",
                framework="PyTorch", displayName="Tests", summary="delivery", tags=[], deliveryType=mode)
    form = dict(metadata_json=json.dumps(meta), role="vendor", created_by="test")
    files = {k: v for k, v in archives().items() if mode in (k, "dual")}
    response = client.post("/real-api/deliveries", data=form, files=files)
    assert response.status_code == 200, response.text
    assert response.json()["versions"][0]["status"] == "pending_review"
    assert client.post("/real-api/deliveries", data=form, files=files).status_code == 400
    approved = client.post("/real-api/algorithms/test/meter/approve", data={"version": "v1.0.0"})
    assert approved.json()["status"] == "ready"
    assert upload_state.load_custom_state()["algorithms"][0]["versions"][0]["reviewedBy"] == "admin"
    for path in (tmp_path / "public").rglob("*"):
        if path.is_file():
            assert path.suffix == ".json" and b"private-test-marker" not in path.read_bytes()
    assert len(list((tmp_path / "vault").rglob("*.zip"))) == int(mode != "black")
    assert len(list((tmp_path / "vault").rglob("*.tar"))) == int(mode != "white")


def test_pair_metrics():
    bad = dict(ok=False, value=None, ms=2)
    good = dict(ok=True, value="001", ms=1)
    rows = [dict(white=bad, black=bad, truth="001"), dict(white=good, black=good, truth="1"),
            dict(white=good, black=bad, truth="001")]
    stats = inspection.summarize("mechnicalcount", rows)
    assert stats["validPairs"] == stats["equal"] == stats["statusDiff"] == 1
    assert stats["white"]["hits"] == 1 and stats["black"]["hits"] == 0


def test_no_arbitrary_services_or_missing_vault(tmp_path, monkeypatch):
    from api import inspection as api
    monkeypatch.setattr(api, "PRIVATE", tmp_path)
    client = TestClient(server.app)
    stream = io.BytesIO()
    Image.new("RGB", (64, 64)).save(stream, "PNG")
    files = {"file": ("x.png", stream.getvalue())}
    url = "/real-api/inspection/LEDmeter/compare"
    assert client.post(url, data={"service": "terminalblock"}, files=files).status_code == 400
    assert client.post(url, data={"service": "LEDmeter"}, files=files).status_code == 403
    assert client.post(url, data={"service": "LEDmeter", "box": "black", "region":"0,0,100,100"}, files=files).status_code == 400
