"""Encrypted upload variants reuse the normal in-memory image transforms."""
import hashlib

from . import refs
from .encrypted_store import get_store
from .nodes import (LSImageReferenceManagerUpload, LSImageReferenceManagerUploadDirect,
                    LSImageUploadFirstLastReferencePack, LSImageReferenceManagerUploadScaled)


class EncryptedReferencesMixin:
    DESCRIPTION = "Encrypted session uploads. Keys exist only in RAM. Re-upload after restarting ComfyUI."

    @classmethod
    def reference_source(cls, file):
        return get_store().source(file)

    @classmethod
    def validate_references(cls, reference_set, input_dir=None):
        for ref in reference_set.references:
            get_store().check(ref.file)

    @classmethod
    def IS_CHANGED(cls, references_json="", **kwargs):
        reference_set = refs.ReferenceSet.from_json(references_json, max_images=cls.MAX_IMAGES)
        try:
            cls.validate_references(reference_set)
        except ValueError:
            return float("nan")  # Force execution to report expired references, never reuse stale tensors.
        return hashlib.sha256((references_json + repr(sorted(kwargs.items()))).encode()).hexdigest()


class LSImageReferenceManagerUploadEncrypt(EncryptedReferencesMixin, LSImageReferenceManagerUpload):
    pass


class LSImageReferenceManagerUploadDirectEncrypt(EncryptedReferencesMixin, LSImageReferenceManagerUploadDirect):
    pass


class LSImageReferenceManagerUploadScaledEncrypt(EncryptedReferencesMixin, LSImageReferenceManagerUploadScaled):
    DESCRIPTION = "Encrypted session uploads with scaled references, matching masks and separately scaled VLM references. Keys stay in RAM. Re-upload after restart."


class LSImageUploadFirstLastReferencePackEncrypt(EncryptedReferencesMixin, LSImageUploadFirstLastReferencePack):
    pass


NODE_CLASS_MAPPINGS = {cls.__name__: cls for cls in (
    LSImageReferenceManagerUploadEncrypt, LSImageReferenceManagerUploadDirectEncrypt,
    LSImageReferenceManagerUploadScaledEncrypt,
    LSImageUploadFirstLastReferencePackEncrypt,
)}
NODE_DISPLAY_NAME_MAPPINGS = {
    "LSImageReferenceManagerUploadEncrypt": "LS Image reference manager (Upload, Encrypt)",
    "LSImageReferenceManagerUploadDirectEncrypt": "LS Image reference manager (Upload, Direct, Encrypt)",
    "LSImageReferenceManagerUploadScaledEncrypt": "LS Image reference manager (Upload, Scaled, Encrypt)",
    "LSImageUploadFirstLastReferencePackEncrypt": "LS Image References Manager (Upload, First/Last, Encrypt)",
}
