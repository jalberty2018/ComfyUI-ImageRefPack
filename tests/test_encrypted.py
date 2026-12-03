import asyncio
import io
import json
import math
import sys
from types import SimpleNamespace

import pytest
from PIL import Image
from cryptography.exceptions import InvalidTag

from image_refpack import encrypted_store, encrypted_nodes, encrypted_routes, media
from image_refpack.encrypted_store import EncryptedStore


@pytest.fixture
def store(tmp_path, monkeypatch):
    value = EncryptedStore(tmp_path / "encrypted")
    monkeypatch.setattr(encrypted_store, "_store", value)
    monkeypatch.setitem(sys.modules, "folder_paths", SimpleNamespace(get_input_directory=lambda: str(tmp_path)))
    yield value
    value.close()


def png():
    buf = io.BytesIO()
    Image.new("RGBA", (12, 8), (255, 0, 0, 127)).save(buf, format="PNG")
    return buf.getvalue()


def test_ciphertext_only_roundtrip_tampering_and_restart(store):
    raw = png()
    name = store.put(raw)
    path = next(store.root.iterdir())
    disk = path.read_bytes()
    assert raw not in disk and not disk.startswith(b"\x89PNG")
    assert len(disk) == len(raw) + 28
    assert store.read(name) == (raw, "image/png")
    path.write_bytes(disk[:-1] + bytes([disk[-1] ^ 1]))
    with pytest.raises(InvalidTag):
        store.read(name)
    path.write_bytes(disk)
    store.entries.clear()  # A restarted process has no keys, even with ciphertext present.
    with pytest.raises(ValueError, match="session restarted"):
        store.read(name)


@pytest.mark.parametrize("name", ["../escape", "lsenc/../escape", "plain.png", "lsenc/" + "g" * 64])
def test_rejects_paths_and_plaintext(store, name):
    with pytest.raises(ValueError):
        store.read(name)


def test_expiry_and_ack_keep_uploads(store, monkeypatch):
    upload, output = store.put(png()), store.put(png(), output=True)
    with pytest.raises(ValueError, match="Only generated"):
        store.delete(upload, output_only=True)
    monkeypatch.setattr(encrypted_store.time, "monotonic", lambda: float("inf"))
    store.expire()
    assert store.read(upload)[0] == png()
    with pytest.raises(ValueError):
        store.read(output)
    assert len(list(store.root.iterdir())) == 1


class Content:
    def __init__(self, data):
        self.data = data

    async def iter_chunked(self, size):
        for offset in range(0, len(self.data), 7):
            yield self.data[offset:offset + 7]


def test_raw_upload_view_thumbnail_and_download_ack(store):
    async def run():
        response = await encrypted_routes.upload(SimpleNamespace(content=Content(png())))
        name = json.loads(response.body)["name"]
        response = await encrypted_routes.view(SimpleNamespace(query={"file": name}))
        assert response.body == png()
        assert response.headers["Cache-Control"] == "no-store, private"
        response = await encrypted_routes.view(SimpleNamespace(query={"file": name, "thumb": "1", "rotate": "90"}))
        assert Image.open(io.BytesIO(response.body)).size == (8, 12)
        output = store.put(png(), output=True)
        await encrypted_routes.acknowledge(SimpleNamespace(query={"file": output}))
        with pytest.raises(ValueError):
            store.read(output)
        assert all(path.suffix == ".enc" for path in store.root.iterdir())
    asyncio.run(run())


def test_upload_rejects_invalid_and_oversized_data(store, monkeypatch):
    from aiohttp import web
    with pytest.raises(web.HTTPBadRequest):
        asyncio.run(encrypted_routes.upload(SimpleNamespace(content=Content(b"not an image"))))
    monkeypatch.setattr(encrypted_routes, "MAX_BYTES", 10)
    with pytest.raises(web.HTTPRequestEntityTooLarge):
        asyncio.run(encrypted_routes.upload(SimpleNamespace(content=Content(png()))))
    assert not list(store.root.iterdir())


def test_http_upload_preview_and_ack(store):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    async def run():
        app = web.Application()
        app.router.add_post("/upload", encrypted_routes.upload)
        app.router.add_get("/view", encrypted_routes.view)
        app.router.add_post("/ack", encrypted_routes.acknowledge)
        async with TestClient(TestServer(app)) as client:
            response = await client.post("/upload", data=png(), headers={"Content-Type": "application/octet-stream"})
            assert response.status == 200
            name = (await response.json())["name"]
            response = await client.get("/view", params={"file": name})
            assert response.status == 200 and await response.read() == png()
            response = await client.post("/ack", params={"file": name})
            assert response.status == 400  # An output ACK must not destroy reusable uploads.
            output = store.put(png(), output=True)
            response = await client.post("/ack", params={"file": output})
            assert response.status == 200
            response = await client.get("/view", params={"file": output})
            assert response.status == 404
    asyncio.run(run())


@pytest.mark.parametrize("cls", [encrypted_nodes.LSImageReferenceManagerUploadEncrypt,
                                 encrypted_nodes.LSImageReferenceManagerUploadDirectEncrypt,
                                 encrypted_nodes.LSImageUploadFirstLastReferencePackEncrypt])
def test_nodes_decrypt_in_ram_preserve_contracts_and_reject_plain_files(store, monkeypatch, cls):
    name = store.put(png())
    references = json.dumps([{"file": name, "rotation": 90}])
    calls = []
    def load(source, **options):
        assert isinstance(source, io.BytesIO)
        assert source.read() == png()
        calls.append(options)
        return "tensor"
    monkeypatch.setattr(media, "load_image", load)
    monkeypatch.setattr(media, "load_mask", load)
    from image_refpack import scaling
    monkeypatch.setattr(scaling, "scale_image", lambda *args: ("scaled", 8, 12))
    result = cls().build(references)
    assert calls and all(call["rotation"] == 90 for call in calls)
    if cls.MAX_IMAGES == 2:
        assert result == ("scaled", None, 8, 12, 0, 0)
    elif "Direct" in cls.__name__:
        assert len(result) == 20 and result[0] == result[10] == "tensor"
    else:
        assert len(result) == 2 and result[0][0] == result[1][0] == "tensor"
    assert isinstance(cls.IS_CHANGED(references), str)
    with pytest.raises(ValueError, match="encrypted upload"):
        cls().build(json.dumps([{"file": "plain.png"}]))
    store.delete(name)
    assert math.isnan(cls.IS_CHANGED(references))
    with pytest.raises(ValueError, match="session restarted"):
        cls().build(references)


def test_pixels_and_masks_match_plain_image_loading(store, tmp_path):
    torch = pytest.importorskip("torch")
    raw = png()
    path = tmp_path / "baseline.png"
    path.write_bytes(raw)  # Test fixture only; production nodes receive BytesIO.
    name = store.put(raw)
    options = dict(rotation=90, mirror=True, crop=[0, 0, 0.5, 1], max_edge=6)
    assert torch.equal(media.load_image(str(path), **options), media.load_image(store.source(name), **options))
    assert torch.equal(media.load_mask(str(path), **options), media.load_mask(store.source(name), **options))


def test_scaled_encrypt_controls_outputs_and_memory_only_scaling(store):
    torch = pytest.importorskip("torch")
    from image_refpack import nodes, scaling
    cls = encrypted_nodes.LSImageReferenceManagerUploadScaledEncrypt
    assert encrypted_nodes.NODE_CLASS_MAPPINGS[cls.__name__] is cls
    assert cls.INPUT_TYPES() == nodes.LSImageReferenceManagerUploadScaled.INPUT_TYPES()
    assert cls.RETURN_NAMES == ("references", "masks", "references_vlm")
    name = store.put(png())
    references = json.dumps([{"file": name, "rotation": 90, "mirror": True}])
    settings = dict(megapixels=0.0001, megapixels_vlm=0.0004, multiple_of=1,
                    resize_mode="crop", upscale_method="area")
    images, masks, vlm = cls().build(references, **settings)
    source = media.load_image(store.source(name), rotation=90, mirror=True, max_edge=0)
    expected, _, _ = scaling.scale_image(source, 0.0001, 1, "crop", "area")
    expected_vlm, _, _ = scaling.scale_image(source, 0.0004, 1, "crop", "area")
    assert torch.equal(images[0], expected)
    assert torch.equal(vlm[0], expected_vlm)
    assert masks[0].shape == images[0].shape[:3]
    assert torch.allclose(masks[0], torch.full_like(masks[0], 128 / 255))
    assert vlm[0].shape[1:3] != images[0].shape[1:3]
    assert images[1:] == masks[1:] == vlm[1:] == (None,) * 9
    assert cls().build() == ((None,) * 10,) * 3
    signature = cls.IS_CHANGED(references, **settings)
    for key, value in dict(megapixels=2, megapixels_vlm=2, multiple_of=32,
                           resize_mode="pad", upscale_method="bilinear").items():
        assert cls.IS_CHANGED(references, **{**settings, key: value}) != signature
    assert all(path.suffix == ".enc" for path in store.root.iterdir())
    with pytest.raises(ValueError, match="encrypted upload"):
        cls().build(json.dumps([{"file": "plain.png"}]))
    store.delete(name)
    assert math.isnan(cls.IS_CHANGED(references, **settings))
    with pytest.raises(ValueError, match="session restarted"):
        cls().build(references, **settings)
