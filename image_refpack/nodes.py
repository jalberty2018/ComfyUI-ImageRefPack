"""LS Image reference manager: image inputs only, no prompt generation."""
from __future__ import annotations
import hashlib
import json
import os
from . import media, refs, scaling, shapes
from .resolution import LSResolutionSelector

DEFAULT_MAX_REFERENCE_EDGE = 2048

def _signature(reference_set: refs.ReferenceSet, input_dir: str) -> str:
    digest = hashlib.sha256()
    for ref in reference_set.references:
        path = refs.reference_path(input_dir, ref.file)
        try:
            stat = os.stat(path)
            digest.update(
                f"{ref.file}:{stat.st_mtime_ns}:{stat.st_size}:{ref.to_dict()}".encode()
            )
        except OSError:
            digest.update(f"{ref.file}:missing".encode())
    return digest.hexdigest()

class ImageReferencePackBase:
    """Internal image-loading base; not registered as a selectable ComfyUI node."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}, "optional": {
            "references_json": ("STRING", {"multiline": True, "dynamicPrompts": False, "default": "", "tooltip": "Reference list written by the image manager. Do not hand-edit."}),
            "max_reference_edge": ("INT", {"default": DEFAULT_MAX_REFERENCE_EDGE, "min": 0, "max": 8192, "step": 64, "tooltip": "Downscale references whose long edge exceeds this. 0 disables the cap."}),
        }}

    MAX_IMAGES = 10
    RETURN_TYPES = ("IMAGE",) * 10
    RETURN_NAMES = tuple(f"image_{i}" for i in range(1, 11))
    FUNCTION = "build"
    CATEGORY = "Image"

    @classmethod
    def reference_source(cls, file):
        import folder_paths
        return str(refs.reference_path(folder_paths.get_input_directory(), file))

    @classmethod
    def validate_references(cls, reference_set, input_dir):
        missing = reference_set.missing_files(input_dir)
        if missing:
            raise ValueError("reference file(s) not found in the ComfyUI input directory: " + ", ".join(missing))

    @classmethod
    def IS_CHANGED(cls, references_json="", max_reference_edge=DEFAULT_MAX_REFERENCE_EDGE, **kwargs):
        import folder_paths
        reference_set = refs.ReferenceSet.from_json(references_json, max_images=cls.MAX_IMAGES)
        return _signature(reference_set, folder_paths.get_input_directory()) + f"|{max_reference_edge}"

    def build(self, references_json="", max_reference_edge=DEFAULT_MAX_REFERENCE_EDGE, **kwargs):
        import folder_paths
        input_dir = folder_paths.get_input_directory()
        reference_set = refs.ReferenceSet.from_json(references_json, max_images=self.MAX_IMAGES)
        self.validate_references(reference_set, input_dir)
        outputs = [None] * self.MAX_IMAGES
        for index, reference in enumerate(reference_set.references):
            outputs[index] = media.load_image(self.reference_source(reference.file), crop=reference.crop, max_edge=max_reference_edge, rotation=reference.rotation, mirror=reference.mirror)
        return tuple(outputs)

class LSOmnicharImagesReferencesManager(ImageReferencePackBase):
    """Nine named slots: removing a reference never moves another role or slot."""

    MAX_IMAGES = 9
    RETURN_TYPES = ("IMAGE",) * 9
    RETURN_NAMES = ("face", "face_2", "face_3", "body", "body_2", "body_3",
                    "cloths", "cloths_2", "cloths_3")
    DESCRIPTION = "Three rows of three uploads: face, body and clothes. Connect matching outputs to Omnichar Encode Character."

    @classmethod
    def _slots(cls, references_json):
        try:
            raw = json.loads(references_json) if references_json else {"slots": {}}
        except (TypeError, json.JSONDecodeError) as error:
            raise refs.ReferenceError("references_json is not valid JSON") from error
        slots = raw.get("slots") if isinstance(raw, dict) else None
        if not isinstance(slots, dict) or any(key not in cls.RETURN_NAMES for key in slots):
            raise refs.ReferenceError("Expected named face, body and cloths slots")
        result = []
        for name in cls.RETURN_NAMES:
            item = slots.get(name)
            if item is None:
                result.append(None)
            elif not isinstance(item, dict) or item.get("kind", "image") != "image":
                raise refs.ReferenceError(f"{name} must contain an image reference")
            else:
                result.append(refs.Reference.from_dict(item))
        return result

    @classmethod
    def IS_CHANGED(cls, references_json="", max_reference_edge=DEFAULT_MAX_REFERENCE_EDGE, **kwargs):
        import folder_paths
        slots = cls._slots(references_json)
        present = refs.ReferenceSet([ref for ref in slots if ref is not None])
        layout = [ref.to_dict() if ref is not None else None for ref in slots]
        return _signature(present, folder_paths.get_input_directory()) + repr((layout, max_reference_edge))

    def build(self, references_json="", max_reference_edge=DEFAULT_MAX_REFERENCE_EDGE, **kwargs):
        import folder_paths
        input_dir = folder_paths.get_input_directory()
        outputs = []
        for name, reference in zip(self.RETURN_NAMES, self._slots(references_json)):
            if reference is None:
                outputs.append(None)
                continue
            path = refs.reference_path(input_dir, reference.file)
            if not path.is_file():
                raise refs.ReferenceError(f"{name}: reference file not found: {reference.file}")
            outputs.append(media.load_image(str(path), crop=reference.crop,
                           max_edge=max_reference_edge, rotation=reference.rotation,
                           mirror=reference.mirror))
        return tuple(outputs)


class LSOmnicharLocalInputImagesReferencesManager(LSOmnicharImagesReferencesManager):
    DESCRIPTION = "Choose nine face, body and clothes references from ComfyUI/input, including subfolders."


class ReferenceScalingMixin:
    """Shared resize controls and cache signature for reference managers."""

    @classmethod
    def INPUT_TYPES(cls):
        # Keep references first for positional workflow serialization.
        inputs = super().INPUT_TYPES()
        inputs["optional"].pop("max_reference_edge")
        inputs["optional"].update({
            "megapixels": ("FLOAT", {"default": 1.05, "min": 0.0, "max": 16.0, "step": 0.01,
                "tooltip": "Target megapixels per image. 0 disables megapixel scaling."}),
            "multiple_of": ("INT", {"default": 16, "min": 1, "max": 128, "step": 1}),
            "resize_mode": (scaling.RESIZE_MODES, {"default": "crop"}),
            "upscale_method": (scaling.UPSCALE_METHODS, {"default": "lanczos"}),
            "width": ("INT", {"default": 0, "min": 0, "max": 16384,
                "tooltip": "Set both width and height above 0 to override megapixels for every image."}),
            "height": ("INT", {"default": 0, "min": 0, "max": 16384,
                "tooltip": "Set both width and height above 0 to override megapixels for every image."}),
        })
        return inputs

    @classmethod
    def IS_CHANGED(cls, references_json="", megapixels=1.05, multiple_of=16,
                   resize_mode="crop", upscale_method="lanczos", width=0, height=0, **kwargs):
        signature = super().IS_CHANGED(references_json, max_reference_edge=0)
        return signature + repr((megapixels, multiple_of, resize_mode, upscale_method, width, height))


class LSImageUploadFirstLastReferencePack(ReferenceScalingMixin, ImageReferencePackBase):
    """Fork-specific first/last-frame upload manager."""

    MAX_IMAGES = 2
    RETURN_TYPES = ("IMAGE", "IMAGE", "INT", "INT", "INT", "INT")
    RETURN_NAMES = ("First image", "Last image", "first_width", "first_height", "last_width", "last_height")

    def build(self, references_json="", megapixels=1.05, multiple_of=16,
              resize_mode="crop", upscale_method="lanczos", width=0, height=0, **kwargs):
        images = super().build(references_json, max_reference_edge=0)
        outputs, dimensions = [], []
        for image in images:
            if image is None:
                outputs.append(None)
                dimensions.extend((0, 0))
            else:
                image, w, h = scaling.scale_image(image, megapixels, multiple_of,
                                                resize_mode, upscale_method, width, height)
                outputs.append(image)
                dimensions.extend((w, h))
        return tuple(outputs + dimensions)


class LSImageLocalInputFirstLastReferencePack(LSImageUploadFirstLastReferencePack):
    """Fork-specific first/last-frame manager using ComfyUI/input."""


class LSImageReferenceManager(ImageReferencePackBase):
    """Carry ten independently sized images over a single connection."""

    RETURN_TYPES = ("IMAGE_REFERENCES", "IMAGE_MASKS")
    RETURN_NAMES = ("references", "masks")
    DESCRIPTION = "Manage up to ten local images and masks. Connect the bundles to LS Reference spitter and LS Mask splitter."

    def build(self, references_json="", max_reference_edge=DEFAULT_MAX_REFERENCE_EDGE, **kwargs):
        import folder_paths
        images = super().build(references_json, max_reference_edge, **kwargs)
        reference_set = refs.ReferenceSet.from_json(references_json, max_images=self.MAX_IMAGES)
        masks = [None] * self.MAX_IMAGES
        for index, reference in enumerate(reference_set.references):
            masks[index] = media.load_mask(
                self.reference_source(reference.file),
                crop=reference.crop, max_edge=max_reference_edge,
                rotation=reference.rotation, mirror=reference.mirror,
            )
        return (images, tuple(masks))


class LSImageReferenceManagerUpload(LSImageReferenceManager):
    """Upload variant of the single-output reference manager."""

    DESCRIPTION = "Upload up to ten images and edit masks. Connect the bundles to LS Reference spitter and LS Mask splitter."


class LSImageReferenceManagerUploadScaled(ReferenceScalingMixin, LSImageReferenceManagerUpload):
    """Upload ten references with matching, independently resized masks."""

    RETURN_TYPES = ("IMAGE_REFERENCES", "IMAGE_MASKS", "IMAGE_REFERENCES")
    RETURN_NAMES = ("references", "masks", "references_vlm")
    DESCRIPTION = "Upload up to ten images with matching masks and a separate megapixel-scaled VLM reference bundle."

    @classmethod
    def INPUT_TYPES(cls):
        inputs = super().INPUT_TYPES()
        inputs["optional"].pop("width")
        inputs["optional"].pop("height")
        inputs["optional"]["megapixels_vlm"] = ("FLOAT", {
            "default": 1.05, "min": 0.0, "max": 16.0, "step": 0.01,
            "tooltip": "Target megapixels per VLM reference. 0 keeps source pixel count before multiple_of rounding.",
        })
        return inputs

    @classmethod
    def IS_CHANGED(cls, references_json="", megapixels=1.05, multiple_of=16,
                   resize_mode="crop", upscale_method="lanczos", megapixels_vlm=1.05, **kwargs):
        return super().IS_CHANGED(references_json, megapixels, multiple_of,
                                  resize_mode, upscale_method) + repr((megapixels_vlm,))

    def build(self, references_json="", megapixels=1.05, multiple_of=16,
              resize_mode="crop", upscale_method="lanczos", megapixels_vlm=1.05, **kwargs):
        images, masks = super().build(references_json, max_reference_edge=0)
        scaled_images, scaled_masks, vlm_images = [], [], []
        for image, mask in zip(images, masks):
            if image is None:
                scaled_images.append(None)
                scaled_masks.append(None)
                vlm_images.append(None)
                continue
            options = (megapixels, multiple_of, resize_mode, upscale_method)
            vlm_image, _, _ = scaling.scale_image(
                image, megapixels_vlm, multiple_of, resize_mode, upscale_method)
            image, _, _ = scaling.scale_image(image, *options)
            # RGB also supports ComfyUI's PIL-backed Lanczos implementation.
            mask, _, _ = scaling.scale_image(mask.unsqueeze(-1).repeat(1, 1, 1, 3), *options)
            scaled_images.append(image)
            scaled_masks.append(mask[..., 0])
            vlm_images.append(vlm_image)
        return tuple(scaled_images), tuple(scaled_masks), tuple(vlm_images)


class LSImageReferenceManagerLocalInputScaled(LSImageReferenceManagerUploadScaled):
    """Scaled reference bundles selected from ComfyUI/input."""

    DESCRIPTION = "Choose up to ten images from ComfyUI/input, including subfolders, with matching masks and a separate megapixel-scaled VLM reference bundle."


class LSImageReferenceManagerDirect(LSImageReferenceManager):
    """Local manager exposing each image and mask as an individual output."""

    RETURN_TYPES = ("IMAGE",) * 10 + ("MASK",) * 10
    RETURN_NAMES = (tuple(f"image_{i}" for i in range(1, 11))
                    + tuple(f"mask_{i}" for i in range(1, 11)))
    DESCRIPTION = "Manage ten local images with ten image outputs and ten matching mask outputs. Empty slots return None."

    def build(self, references_json="", max_reference_edge=DEFAULT_MAX_REFERENCE_EDGE, **kwargs):
        images, masks = super().build(references_json, max_reference_edge, **kwargs)
        return images + masks


class LSImageReferenceManagerUploadDirect(LSImageReferenceManagerDirect):
    DESCRIPTION = "Upload and edit ten images with ten image outputs and ten matching mask outputs. Empty slots return None."


class LSReferenceCombiner:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}, "optional": {
            f"image_{i}": ("IMAGE",) for i in range(1, 11)
        }}

    RETURN_TYPES = ("IMAGE_REFERENCES",)
    RETURN_NAMES = ("references",)
    FUNCTION = "combine"
    CATEGORY = "Image"
    DESCRIPTION = "Combine up to ten images into a references bundle. Empty slots and individual dimensions are preserved."

    def combine(self, **kwargs):
        return (tuple(kwargs.get(f"image_{i}") for i in range(1, 11)),)


class LSMaskCombiner:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}, "optional": {
            f"mask_{i}": ("MASK",) for i in range(1, 11)
        }}

    RETURN_TYPES = ("IMAGE_MASKS",)
    RETURN_NAMES = ("masks",)
    FUNCTION = "combine"
    CATEGORY = "Image"
    DESCRIPTION = "Combine up to ten masks into a masks bundle. Empty slots and individual dimensions are preserved."

    def combine(self, **kwargs):
        return (tuple(kwargs.get(f"mask_{i}") for i in range(1, 11)),)


class LSReferenceSpitter:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"references": ("IMAGE_REFERENCES",)}}

    RETURN_TYPES = ("IMAGE",) * 10
    RETURN_NAMES = tuple(f"image_{i}" for i in range(1, 11))
    FUNCTION = "split"
    CATEGORY = "Image"
    DESCRIPTION = "Split LS Image reference manager's bundle into ten images. Empty slots return None."

    def split(self, references):
        if not isinstance(references, (tuple, list)) or len(references) != 10:
            raise ValueError("Expected ten image slots from LS Image reference manager")
        return tuple(references)


class LSMaskSplitter:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"masks": ("IMAGE_MASKS",)}}

    RETURN_TYPES = ("MASK",) * 10
    RETURN_NAMES = tuple(f"mask_{i}" for i in range(1, 11))
    FUNCTION = "split"
    CATEGORY = "Image"
    DESCRIPTION = "Split the managers' masks bundle into ten masks in image order."

    def split(self, masks):
        if not isinstance(masks, (tuple, list)) or len(masks) != 10:
            raise ValueError("Expected ten mask slots from LS Image reference manager")
        return tuple(masks)


class MatchReferenceShapes:
    """Pads image_2 onwards to image_1's aspect ratio. Empty inputs stay empty."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {}, "optional": {name: ("IMAGE",) for name in cls.RETURN_NAMES}}

    RETURN_TYPES = ("IMAGE",) * 10
    RETURN_NAMES = tuple(f"image_{i}" for i in range(1, 11))
    FUNCTION = "match"
    CATEGORY = "Image"
    DESCRIPTION = "Adds white space around images 2-10 so they have the same aspect ratio as image 1. Use it before models that stretch every reference to the first one's shape, such as Ming Image."

    def match(self, **kwargs):
        images = [kwargs.get(name) for name in self.RETURN_NAMES]
        first = images[0]
        if first is None: return tuple(images)
        return (first, *(None if image is None else shapes.pad_to_shape(image, first) for image in images[1:]))


NODE_CLASS_MAPPINGS = {
    "MatchReferenceShapes": MatchReferenceShapes,
    "LSImageReferenceManagerLocalInputScaled": LSImageReferenceManagerLocalInputScaled,
    "LSImageReferenceManagerUploadScaled": LSImageReferenceManagerUploadScaled,
    "LSResolutionSelector": LSResolutionSelector,
    "LSImageReferenceManagerDirect": LSImageReferenceManagerDirect,
    "LSImageReferenceManagerUploadDirect": LSImageReferenceManagerUploadDirect,
    "LSReferenceCombiner": LSReferenceCombiner,
    "LSMaskCombiner": LSMaskCombiner,
    "LSMaskSplitter": LSMaskSplitter,
    "LSImageReferenceManagerUpload": LSImageReferenceManagerUpload,
    "LSImageReferenceManager": LSImageReferenceManager,
    "LSReferenceSpitter": LSReferenceSpitter,
    "LSOmnicharLocalInputImagesReferencesManager": LSOmnicharLocalInputImagesReferencesManager,
    "LSOmnicharImagesReferencesManager": LSOmnicharImagesReferencesManager,
    "LSImageUploadFirstLastReferencePack": LSImageUploadFirstLastReferencePack,
    "LSImageLocalInputFirstLastReferencePack": LSImageLocalInputFirstLastReferencePack,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MatchReferenceShapes": "Match Reference Shapes",
    "LSImageReferenceManagerLocalInputScaled": "LS Image reference manager (Local Input, Scaled)",
    "LSImageReferenceManagerUploadScaled": "LS Image reference manager (Upload, Scaled)",
    "LSResolutionSelector": "LS Resolution Selector",
    "LSImageReferenceManagerDirect": "LS Image reference manager (Local Input, 10 Images + 10 Masks)",
    "LSImageReferenceManagerUploadDirect": "LS Image reference manager (Upload, 10 Images + 10 Masks)",
    "LSReferenceCombiner": "LS Reference combiner",
    "LSMaskCombiner": "LS Mask combiner",
    "LSMaskSplitter": "LS Mask splitter",
    "LSImageReferenceManagerUpload": "LS Image reference manager (Upload)",
    "LSImageReferenceManager": "LS Image reference manager (Local)",
    "LSReferenceSpitter": "LS Reference spitter",
    "LSOmnicharLocalInputImagesReferencesManager": "LS Omnichar Images References Manager (Local Input)",
    "LSOmnicharImagesReferencesManager": "LS Omnichar Images References Manager (Upload)",
    "LSImageUploadFirstLastReferencePack": "LS Image References Manager (Upload, First/Last)",
    "LSImageLocalInputFirstLastReferencePack": "LS Image References Manager (Local Input, First/Last)",
}
