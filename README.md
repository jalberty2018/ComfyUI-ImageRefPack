# LS Image References Manager

Image-only reference nodes with crop, rotation, horizontal mirroring and optional
downscaling, bundled image and mask outputs, and the native ComfyUI Mask Editor.

## Nodes

| Display name | Node ID | Outputs | Source |
| --- | --- | --- | --- |
| LS Save Image | `LSSaveImage` | `images` | `images` input; optional browser download (default: off) |
| LS Image reference manager (Local) | `LSImageReferenceManager` | `references`, `masks` | Local input |
| LS Image reference manager (Upload) | `LSImageReferenceManagerUpload` | `references`, `masks` | Upload |
| LS Image reference manager (Local Input, 10 Images + 10 Masks) | `LSImageReferenceManagerDirect` | `image_1`–`image_10`, `mask_1`–`mask_10` | Local input |
| LS Image reference manager (Upload, 10 Images + 10 Masks) | `LSImageReferenceManagerUploadDirect` | `image_1`–`image_10`, `mask_1`–`mask_10` | Upload |
| LS Resolution Selector | `LSResolutionSelector` | `width`, `height` | Optional `image` input |
| LS Reference spitter | `LSReferenceSpitter` | `image_1` through `image_10` | `references` input |
| LS Mask splitter | `LSMaskSplitter` | `mask_1` through `mask_10` | `masks` input |
| LS Reference combiner | `LSReferenceCombiner` | `references` | `image_1` through `image_10` inputs |
| LS Mask combiner | `LSMaskCombiner` | `masks` | `mask_1` through `mask_10` inputs |
| LS Image References Manager (Upload, First/Last) | `LSImageUploadFirstLastReferencePack` | `First image`, `Last image`, `first_width`, `first_height`, `last_width`, `last_height` | Upload |
| LS Image References Manager (Local Input, First/Last) | `LSImageLocalInputFirstLastReferencePack` | `First image`, `Last image`, `first_width`, `first_height`, `last_width`, `last_height` | Local input |
| LS Omnichar Images References Manager (Upload) | `LSOmnicharImagesReferencesManager` | `face`, `face_2`, `face_3`, `body`, `body_2`, `body_3`, `cloths`, `cloths_2`, `cloths_3` | Upload |
| LS Omnichar Images References Manager (Local Input) | `LSOmnicharLocalInputImagesReferencesManager` | Same nine named outputs | Local input |

The old ten-output managers have been removed. In existing workflows,
replace them with **LS Image reference manager (Upload)** or **LS Image reference
manager (Local)** and connect **LS Reference spitter** for the ten image outputs.

For full workflow descriptions and required models, refer to [Qwen Image 2.1 reference editing](https://hearmemanai.com/comfyui-workflows/qwen-image-2-1-reference/) on hearmemanai.com. To run it on Runpod, deploy the [Image Generation Runpod template](https://hearmemanai.com/runpod-templates/qwen/) with `download_qwen_21=true`, which downloads the Qwen Image 2.1 models and installs the workflow.

## Install

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/jalberty2018/ComfyUI-ImageRefPack.git
```

Restart ComfyUI and refresh the browser after installing or updating.
All node names and IDs now start with `LS`. Search for `LS` to find the pack's
nodes. Workflows saved with earlier IDs need their nodes replaced or IDs updated.
After updating from the previous repository name, recreate the splitter nodes
and reconnect their inputs in saved workflows if they retain the old bundle types.

## Use

Find the nodes under **Image**. Click the add tile to upload images, or to
browse the ComfyUI server's local `input` directory (including subfolders) in a
Local Input node. Local selection supports filename filtering and needs no upload.
Images fill the grid in output order: 5 x 2 for ten images, 2 x 1 for first/last.
Empty outputs return `None`.

Connect **LS Image reference manager (Local)** → `references` → **LS Reference spitter** to
carry all ten image slots over one connection. The manager uses the local input
picker and the same editing and downscaling controls as the ten-image manager.
The splitter preserves image order, individual dimensions and empty slots.
The bundle uses the custom `IMAGE_REFERENCES` type for these two nodes.
Use **LS Image reference manager (Upload)** to upload images instead of selecting
local input files. It has the same bundled `references` output and connects to
the same **LS Reference spitter**, with editing and downscaling preserved.

### Masks

The **10 Images + 10 Masks** variants expose twenty individual outputs instead
of bundles: ten images followed by ten corresponding masks. Both Upload and
Local Input retain the same picker, crop, rotation, mirroring, size cap and Mask
Editor. Empty slots return `None`; no splitter is needed.

Use **LS Reference combiner** to bundle ten image inputs into one `references`
output, or **LS Mask combiner** to bundle ten mask inputs into one `masks` output.
All inputs are optional. Unconnected slots remain empty without shifting other
slots. Images and masks retain their original dimensions and batch sizes.
Connect these bundles to the matching splitters to recover the individual inputs.

Both bundled managers have a **brush icon next to the scissors** on each image
thumbnail. Click it to open that image in the standard **ComfyUI Mask Editor**.
Save writes the editor's new image file back to that reference; Cancel leaves it
unchanged. The original source file is not overwritten. The editor opens the
source image; the manager applies its crop, rotation, mirror and size cap to both
the saved image and its mask afterwards.

Connect `masks` to **LS Mask splitter** to obtain `mask_1` through `mask_10`, matched
to the image outputs. Masks use ComfyUI's inverted alpha convention: white is
masked, black is unmasked. Images without transparency produce an all-black mask
with the image's dimensions; empty reference slots return `None`. Saved masks
survive workflow reloads through their image files in ComfyUI/input.
The masks bundle has type `IMAGE_MASKS`.

On the image managers, double-click a tile or use its edit control to crop, rotate or mirror it.
Those managers share the Crop presets: **Free**, **1:1 (Square)**,
**2:3 (Portrait Photo)**, **3:2 (Photo)**, **3:4 (Portrait Standard)**,
**4:3 (Standard)**, **9:16 (Portrait Widescreen)**, **16:9 (Widescreen)**,
and **21:9 (Ultrawide)**. Free releases the aspect lock for manual cropping.
The ten-image nodes retain `max_reference_edge` (0 disables downscaling).

### Scaled reference bundles

`LS Image reference manager (Upload, Scaled)` (`LSImageReferenceManagerUploadScaled`) and `LS Image reference manager (Local Input, Scaled)` (`LSImageReferenceManagerLocalInputScaled`) provide ten-slot `references`, `masks`, and `references_vlm` bundles. The local variant selects existing images from `ComfyUI/input`, including subfolders.

`megapixels` controls references and their matching masks; `megapixels_vlm` independently controls VLM references (default 1.05). Both image bundles are scaled directly from the source after editor transforms, using the shared `multiple_of`, `resize_mode`, and `upscale_method` controls described below. Empty slots stay empty. Connect either reference bundle to LS Reference spitter. These two nodes do not expose width or height overrides.

### First/Last scaling

Both First/Last variants use the calculations from
[Scale Image to Total Pixels Adv](https://github.com/BigStationW/ComfyUi-Scale-Image-to-Total-Pixels-Advanced).
The scaler is integrated; installing that separate custom node is unnecessary.

- `megapixels`: target pixel count per image (default 1.05); 0 keeps the source size before multiple alignment.
- `multiple_of`: round each target dimension down to this multiple (default 16; the selected multiple is also the minimum output dimension).
- `resize_mode`: `stretch`, centered `crop` (default), or black `pad`.
- `upscale_method`: `nearest-exact`, `bilinear`, `area`, `bicubic`, or `lanczos` (default).
- `width` and `height`: optional fixed target dimensions. Set both above 0 to override megapixels; these dimensions are also aligned to `multiple_of`. Zero means automatic. Fields can be converted to connected inputs in ComfyUI.

The same settings apply independently to both images, after orientation and the
editor crop. Without a fixed width/height pair, each image keeps its own aspect
ratio before alignment. Outputs 0 and 1 remain First image and Last image;
four appended INT outputs report the actual scaled dimensions:
`first_width`, `first_height`, `last_width`, `last_height`.
An absent image returns `None` with width/height 0.

These nodes do not generate prompts and have no video or audio support.

### Omnichar character references

Add **LS Omnichar Images References Manager (Upload)** from **Image**. Its three rows
are **Face**, **Body**, and **Clothes**, each with three fixed image slots.
Click a slot to upload or replace one image, or drop an image onto that slot.
Use its × button to clear it. Empty slots return `None`; other images never
shift when a slot is cleared. The workflow preserves every slot assignment.

Connect the nine outputs to the identically named inputs on Omnichar's
**Encode Character** node. The Clothes outputs use `cloths`, `cloths_2`,
and `cloths_3` to match Omnichar's input spelling. `max_reference_edge`
limits the longest image edge (default 2048; 0 disables downscaling).
Both Omnichar managers include the same editor as the image managers. Click the
**scissors** button at the top left of a loaded image to crop (including aspect-ratio
presets), rotate or mirror it. **Save** applies the edits to that slot and its preview;
**Cancel** leaves it unchanged. Edits are preserved in the workflow and applied to
the corresponding image output. Clear crop and Reset remove the respective edits.

**LS Omnichar Images References Manager (Local Input)** has the same three rows and
nine outputs. Click a slot to browse images already in the ComfyUI server's
`input` folder, including subfolders. Filter by filename and click an image to
assign it to that exact slot. No upload is needed. Selecting an occupied slot
replaces only that reference; the × button clears it without moving other images.

## LS Resolution selector

**LS Resolution Selector** (`LSResolutionSelector`, under **Image**) uses the
native ComfyUI Resolution Selector for aspect ratio, megapixels and multiple.
The **Use original image resolution** switch appears first. When enabled,
only `multiple` remains visible below the switch: the input image dimensions
are rounded to its nearest multiple, with a minimum of one multiple per axis.
The aspect ratio list also offers **Use original aspect ratio**, which uses the
connected image's proportions and scales to the selected `megapixels`, rounding
both dimensions to `multiple`. Rounding can slightly change the final ratio.
An image is required for either original-image mode; otherwise it is optional.
The resulting width and height are displayed below the controls after execution.
The node only calculates dimensions; it does not resize the supplied image.

This node has its own LS ID and does not require ComfyUI-P-H3-Image-Tools.

## LS Save Image

**LS Save Image** (`LSSaveImage`) extends ComfyUI's **Save Image (Advanced)**,
preserving its format, bit depth, color space, channels, metadata, preview and
image output. The `download` toggle defaults to **off**. Enable it to download
each saved file in the browser after execution, in addition to saving it in the
server's output directory. Your browser may request permission for multiple
downloads when saving a batch. Requires a ComfyUI version with Save Image
(Advanced). Restart ComfyUI and refresh the browser after updating.

## Encrypt variants (session-only storage)

Five additional nodes leave only AES-256-GCM ciphertext on the ComfyUI server:

| Node ID | Display name |
| --- | --- |
| `LSSaveImageEncrypt` | LS Save Image (Encrypt) |
| `LSImageReferenceManagerUploadEncrypt` | LS Image reference manager (Upload, Encrypt) |
| `LSImageReferenceManagerUploadDirectEncrypt` | LS Image reference manager (Upload, Direct, Encrypt) |
| `LSImageReferenceManagerUploadScaledEncrypt` | LS Image reference manager (Upload, Scaled, Encrypt) |
| `LSImageUploadFirstLastReferencePackEncrypt` | LS Image References Manager (Upload, First/Last, Encrypt) |

Install `requirements.txt` with ComfyUI's Python interpreter, restart ComfyUI,
and refresh the browser. The original nodes and existing workflows are unchanged.
Encrypt Save requires the same recent ComfyUI as LS Save Image.

The Scaled Encrypt variant preserves all scaling controls (`megapixels`,
`multiple_of`, `resize_mode`, `upscale_method`, `megapixels_vlm`) and the three
ten-slot outputs: `references`, `masks`, `references_vlm`. Scaling and mask
processing happen in RAM through the same encrypted upload/preview routes.

Uploads use a dedicated raw-body route, never the normal multipart upload handler.
Encoding, decoding, thumbnails and mask editing stay in memory. Ciphertext is stored
under `ComfyUI/temp/ls-encrypted/<session>/` (or the configured temp directory),
with a new random key and nonce per file. Keys exist only in process RAM; neither
keys nor image bytes are included in workflow JSON. Upload IDs are opaque and
immutable, and uploads stay available until the ComfyUI session ends. These nodes
retain the original image/mask socket layouts, crop, rotate, mirror and scaling
behavior. Their mask editor provides paint, erase, brush size and clear controls
and saves through the encrypted route rather than the native mask editor.

Encrypt Save supports PNG (8/16-bit) and EXR (16/32-bit float), including workflow
metadata unless ComfyUI disables metadata. PNG preserves input channels. EXR has
the input color-space options and a clipped 8-bit PNG preview. AVIF, the advanced
PNG channel selector and server subfolder naming are not exposed by this variant.
The filename prefix is a sanitized browser filename, with a unique run suffix.
It outputs the original IMAGE tensor for further processing.

The `download` switch defaults to **on**. The browser receives normal image bytes
into a Blob, displays a preview and retains a download link. After receipt, it
acknowledges removal of the server ciphertext and key. This confirms browser
receipt, not saving to the user's Downloads folder. With `download` off, the
preview/link still receives the bytes but no automatic download is triggered.
Unreceived outputs expire after one hour (cleanup runs every minute). Each queue
execution regenerates the save artifacts even if upstream images are cached.
Uploads/individual encoded files are limited to 256 MiB.

After a crash or restart, **upload/generate again**: there is intentionally no key
recovery. Graceful shutdown removes the session's encrypted files; a crash may
leave unreadable `.enc` files behind. Browser preview/download links last only
until the node is rerun, removed or the page is closed/refreshed. Browser download
blocking can be handled using the displayed links. Previews and downloads use
`Cache-Control: no-store`; downloaded files on the user's own computer are normal
unencrypted images.

This protects this extension's image files on the server SSD. It does not change
other nodes: downstream ordinary Save/Preview nodes can still write plaintext.
It assumes no swap/core dumps or proxy request-body spooling to disk. Protect the
ComfyUI connection as usual; image IDs grant access during the live session and
encryption at rest is not a substitute for access control or HTTPS.

### Match Reference Shapes

Some models, such as Ming Image, stretch every reference to the shape of the first one. Put **Match Reference Shapes** between the manager and the model to prevent that. It adds white space around images 2 to 10 until they have image 1's aspect ratio, and never scales or crops them. Empty inputs stay empty.

For managers that output a references bundle, connect **LS Reference spitter** before **Match Reference Shapes** to expose the ten individual image inputs.

## Development

```bash
pytest -q --confcutdir=tests
node --check web/image_refpack.js
```
