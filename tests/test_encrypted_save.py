"""Exercise the save node with an in-memory codec and no ComfyUI server installed."""
import importlib.util
import io
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from image_refpack import encrypted_store
from image_refpack.encrypted_store import EncryptedStore


@pytest.fixture
def save_node(tmp_path, monkeypatch):
    store = EncryptedStore(tmp_path)
    monkeypatch.setattr(encrypted_store, "_store", store)
    class StandardSaver:
        hidden = SimpleNamespace(prompt={"test": "prompt"}, extra_pnginfo={"workflow": {}})

        @classmethod
        def execute(cls, *args):
            raise AssertionError("Must never call the native disk saver")

    def output(*values, ui):
        return SimpleNamespace(result=values, ui=ui)

    def encode(image, kind, depth, colorspace):
        image.calls.append((kind, depth, colorspace))
        buf = io.BytesIO()
        Image.new("RGB", (4, 3), "red").save(buf, format="PNG")
        return buf.getvalue() if kind == "png" else b"EXR encoded in memory"

    def inject(data, *args):
        return data + b"encrypted workflow metadata"

    api = SimpleNamespace(NodeOutput=output)
    for module, value in {
        "comfy_api.latest": SimpleNamespace(IO=api),
        "comfy_extras.nodes_images": SimpleNamespace(SaveImageAdvanced=StandardSaver,
            _encode_image=encode, inject_png_metadata=inject, inject_exr_metadata=inject),
        "comfy.cli_args": SimpleNamespace(args=SimpleNamespace(disable_metadata=False)),
    }.items():
        monkeypatch.setitem(sys.modules, module, value)
    spec = importlib.util.spec_from_file_location("image_refpack._save_test", Path(__file__).parents[1] / "image_refpack/save_image.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module.LSSaveImageEncrypt, store
    store.close()


class Tensor:
    def __init__(self):
        self.calls = []

    def clamp(self, *args):
        return self


@pytest.mark.parametrize("kind,depth", [("png", "8-bit"), ("png", "16-bit"),
                                        ("exr", "16-bit float"), ("exr", "32-bit float")])
def test_save_encrypts_metadata_outputs_and_preview_without_native_saver(save_node, kind, depth):
    node, store = save_node
    batch = [Tensor(), Tensor()]
    result = node.execute(batch, "../test", {"format": kind, "bit_depth": depth}, download=True)
    assert result.result[0] is batch
    assert "images" not in result.ui  # No native /view previews or asset-manager writes.
    assert result.ui["ls_download"] == [True]
    assert math.isnan(node.fingerprint_inputs())
    entries = result.ui["ls_encrypted_images"]
    assert len(entries) == 2
    for entry in entries:
        assert "/" not in entry["filename"] and "\\" not in entry["filename"]
        assert entry["filename"].endswith("." + kind)
        assert b"encrypted workflow metadata" in store.read(entry["file"])[0]
        assert store.read(entry["preview"])[1] == "image/png"
    for path in store.root.iterdir():
        assert path.suffix == ".enc"
        assert b"encrypted workflow metadata" not in path.read_bytes()
    assert len(list(store.root.iterdir())) == (2 if kind == "png" else 4)


def test_partial_save_failure_removes_prior_artifacts(save_node, monkeypatch):
    node, store = save_node
    put = store.put
    calls = 0
    def fail(data, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk full")
        return put(data, *args, **kwargs)
    monkeypatch.setattr(store, "put", fail)
    with pytest.raises(OSError, match="disk full"):
        node.execute([Tensor(), Tensor()], "image", {"format": "png", "bit_depth": "8-bit"})
    assert not store.entries and not list(store.root.iterdir())


def test_unsupported_format_never_falls_back_to_disk(save_node):
    node, store = save_node
    with pytest.raises(ValueError, match="PNG and EXR"):
        node.execute([Tensor()], "image", {"format": "avif", "bit_depth": "auto"})
    assert not list(store.root.iterdir())
