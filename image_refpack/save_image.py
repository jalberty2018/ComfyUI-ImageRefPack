"""Native advanced image saving with an opt-in browser download."""
from comfy_api.latest import IO
from comfy_extras.nodes_images import SaveImageAdvanced


class LSSaveImage(SaveImageAdvanced):
    @classmethod
    def define_schema(cls):
        schema = super().define_schema()
        schema.node_id = "LSSaveImage"
        schema.display_name = "LS Save Image"
        schema.category = "Image"
        schema.inputs.append(IO.Boolean.Input(
            "download", default=False,
            tooltip="Download saved files in the browser after rendering. Files are also saved in ComfyUI's output directory.",
        ))
        return schema

    @classmethod
    def execute(cls, images, filename_prefix, format, download=False):
        result = super().execute(images, filename_prefix, format)
        result.ui["ls_download"] = [bool(download)]
        return result


class LSSaveImageEncrypt(LSSaveImage):
    """Use only ComfyUI's byte encoders; never call its filesystem save/preview code."""

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        # Outputs are disposable; cached download IDs may already have been deleted.
        return float("nan")

    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="LSSaveImageEncrypt", display_name="LS Save Image (Encrypt)",
            category="Image", is_output_node=True,
            description="Session-only encrypted storage. Download/preview in RAM. Re-generate after restart or expiry. PNG and EXR only.",
            inputs=[
                IO.Image.Input("images"),
                IO.String.Input("filename_prefix", default="ComfyUI"),
                IO.DynamicCombo.Input("format", options=[
                    IO.DynamicCombo.Option("png", [
                        IO.Combo.Input("bit_depth", options=["8-bit", "16-bit"], default="8-bit"),
                    ]),
                    IO.DynamicCombo.Option("exr", [
                        IO.Combo.Input("bit_depth", options=["16-bit float", "32-bit float"], default="16-bit float"),
                        IO.Combo.Input("input_color_space", options=["sRGB", "HDR", "linear", "linear ACEScg"], default="sRGB"),
                    ]),
                ]),
                IO.Boolean.Input("download", default=True),
            ],
            hidden=[IO.Hidden.prompt, IO.Hidden.extra_pnginfo],
            outputs=[IO.Image.Output(display_name="images")],
        )

    @classmethod
    def execute(cls, images, filename_prefix, format, download=True):
        import re
        import secrets
        from comfy.cli_args import args
        from comfy_extras.nodes_images import _encode_image, inject_png_metadata, inject_exr_metadata
        from .encrypted_store import get_store

        kind = format["format"]
        depth = format["bit_depth"]
        if kind not in ("png", "exr"):
            raise ValueError("Encrypt saving supports PNG and EXR only; no disk-based encoders are used")
        colorspace = format.get("input_color_space", "sRGB")
        prefix = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", filename_prefix).strip(". ")[:120] or "ComfyUI"
        run = secrets.token_hex(4)
        store, results, created = get_store(), [], []
        try:
            for index, image in enumerate(images):
                encoded = _encode_image(image, kind, depth, colorspace)
                if not args.disable_metadata:
                    if kind == "png":
                        encoded = inject_png_metadata(encoded, cls.hidden.prompt, cls.hidden.extra_pnginfo)
                    else:
                        encoded = inject_exr_metadata(encoded, cls.hidden.prompt, cls.hidden.extra_pnginfo, colorspace)
                name = store.put(encoded, "image/png" if kind == "png" else "image/x-exr", output=True)
                created.append(name)
                preview = name
                if kind == "exr":
                    preview = store.put(_encode_image(image.clamp(0, 1), "png", "8-bit", "sRGB"), output=True)
                    created.append(preview)
                results.append({"file": name, "preview": preview,
                                "filename": f"{prefix.replace('%batch_num%', str(index))}_{run}_{index:05}.{kind}"})
        except BaseException:
            for name in created:
                try:
                    store.delete(name)
                except OSError:
                    pass
            raise
        return IO.NodeOutput(images, ui={"ls_encrypted_images": results, "ls_download": [bool(download)]})
