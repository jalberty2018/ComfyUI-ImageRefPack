import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

export function encryptedUrl(file) {
    return api.apiURL(`/image_refpack/encrypted/view?${new URLSearchParams({ file })}`);
}

export async function uploadEncrypted(file) {
    // Raw bytes: the normal multipart upload handler may spool plaintext to disk.
    const response = await api.fetchApi("/image_refpack/encrypted/upload", {
        method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" },
    });
    if (!response.ok) throw new Error(await response.text());
    return (await response.json()).name;
}

export async function receiveEncrypted(file) {
    const response = await fetch(encryptedUrl(file), { cache: "no-store" });
    if (!response.ok) throw new Error(await response.text());
    return response.blob();
}

async function acknowledge(file) {
    const response = await api.fetchApi(`/image_refpack/encrypted/ack?${new URLSearchParams({ file })}`, { method: "POST" });
    if (!response.ok) console.warn("Encrypted file cleanup deferred until expiry");
}

// Dedicated RAM-only mask editor. Never invokes the native /upload/mask route.
export async function openEncryptedMaskEditor(file, onSave) {
    const blob = await receiveEncrypted(file);
    const url = URL.createObjectURL(blob);
    const image = new Image();
    image.src = url;
    try { await image.decode(); } finally { URL.revokeObjectURL(url); }
    const dialog = document.createElement("dialog");
    dialog.style.cssText = "max-width:90vw;max-height:90vh;background:#222;color:white;padding:16px;";
    const heading = document.createElement("p");
    heading.textContent = "Encrypted mask editor — paint red to mask, erase to restore";
    const canvas = document.createElement("canvas");
    canvas.width = image.naturalWidth; canvas.height = image.naturalHeight;
    canvas.style.cssText = "display:block;max-width:80vw;max-height:65vh;touch-action:none;cursor:crosshair";
    const context = canvas.getContext("2d");
    const original = document.createElement("canvas");
    original.width = canvas.width; original.height = canvas.height;
    const source = original.getContext("2d"); source.drawImage(image, 0, 0);
    const pixels = source.getImageData(0, 0, canvas.width, canvas.height);
    const mask = document.createElement("canvas");
    mask.width = canvas.width; mask.height = canvas.height;
    const brush = mask.getContext("2d");
    const maskPixels = brush.createImageData(canvas.width, canvas.height);
    for (let i = 0; i < pixels.data.length; i += 4) {
        maskPixels.data[i] = 255;
        maskPixels.data[i + 3] = 255 - pixels.data[i + 3];
    }
    brush.putImageData(maskPixels, 0, 0);
    const redraw = () => {
        context.clearRect(0, 0, canvas.width, canvas.height);
        context.drawImage(original, 0, 0);
        context.globalAlpha = 0.6; context.drawImage(mask, 0, 0); context.globalAlpha = 1;
    };
    const size = document.createElement("input"); size.type = "range";
    size.min = 1; size.max = Math.max(100, Math.round(canvas.width / 4)); size.value = 40;
    size.setAttribute("aria-label", "Brush size in image pixels");
    const mode = document.createElement("button"); mode.textContent = "Mode: paint";
    let erase = false, drawing = false, last = null;
    mode.onclick = () => { erase = !erase; mode.textContent = erase ? "Mode: erase" : "Mode: paint"; };
    const paint = (event) => {
        const rect = canvas.getBoundingClientRect();
        const point = [(event.clientX - rect.left) * canvas.width / rect.width,
                       (event.clientY - rect.top) * canvas.height / rect.height];
        brush.globalCompositeOperation = erase ? "destination-out" : "source-over";
        brush.strokeStyle = "red"; brush.fillStyle = "red";
        brush.lineWidth = Number(size.value); brush.lineCap = "round";
        brush.beginPath(); brush.moveTo(...(last || point)); brush.lineTo(...point); brush.stroke();
        brush.beginPath(); brush.arc(...point, Number(size.value) / 2, 0, Math.PI * 2); brush.fill();
        last = point; redraw();
    };
    canvas.onpointerdown = (event) => { drawing = true; last = null; canvas.setPointerCapture(event.pointerId); paint(event); };
    canvas.onpointermove = (event) => { if (drawing) paint(event); };
    canvas.onpointerup = canvas.onpointercancel = () => { drawing = false; last = null; };
    const clear = document.createElement("button"); clear.textContent = "Clear mask";
    clear.onclick = () => { brush.clearRect(0, 0, mask.width, mask.height); redraw(); };
    const cancel = document.createElement("button"); cancel.textContent = "Cancel";
    cancel.onclick = () => dialog.close();
    const save = document.createElement("button"); save.textContent = "Save encrypted mask";
    const status = document.createElement("p");
    save.onclick = async () => {
        save.disabled = true;
        try {
            const alpha = brush.getImageData(0, 0, mask.width, mask.height).data;
            const output = source.createImageData(canvas.width, canvas.height);
            output.data.set(pixels.data);
            for (let i = 3; i < output.data.length; i += 4) output.data[i] = 255 - alpha[i];
            const result = document.createElement("canvas"); result.width = canvas.width; result.height = canvas.height;
            result.getContext("2d").putImageData(output, 0, 0);
            const encoded = await new Promise((resolve) => result.toBlob(resolve, "image/png"));
            if (!encoded) throw new Error("Could not encode mask");
            onSave(await uploadEncrypted(encoded));
            dialog.close();
        } catch (error) { status.textContent = error.message; }
        finally { save.disabled = false; }
    };
    dialog.append(heading, canvas, size, mode, clear, save, cancel, status);
    dialog.addEventListener("close", () => dialog.remove(), { once: true });
    document.body.appendChild(dialog); redraw(); dialog.showModal();
}

app.registerExtension({
    name: "LS.EncryptedSave",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LSSaveImageEncrypt") return;
        const created = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            created?.apply(this, arguments);
            this._encryptedUrls = [];
            this._encryptedPanel = document.createElement("div");
            // Let ComfyUI allocate the remaining node height to this widget.
            // Grid rows share that space and scroll when a batch needs more room.
            this._encryptedPanel.style.cssText = "display:grid;grid-auto-rows:minmax(120px,1fr);gap:8px;overflow:auto;width:100%;height:100%;min-width:0;min-height:0;box-sizing:border-box";
            this.addDOMWidget("encrypted_previews", "custom", this._encryptedPanel, {
                serialize: false,
                getMinHeight: () => 120,
                getHeight: () => "100%",
            });
            this.setSize?.([Math.max(this.size?.[0] || 0, 340), Math.max(this.size?.[1] || 0, 440)]);
        };
        const executed = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            executed?.apply(this, arguments);
            this._encryptedGeneration = (this._encryptedGeneration || 0) + 1;
            const generation = this._encryptedGeneration;
            for (const url of this._encryptedUrls || []) URL.revokeObjectURL(url);
            this._encryptedUrls = [];
            this._encryptedPanel.replaceChildren();
            for (const entry of message.ls_encrypted_images || []) {
                const row = document.createElement("div");
                row.style.cssText = "display:flex;flex-direction:column;min-width:0;min-height:0;overflow:hidden";
                const button = document.createElement("button"); button.textContent = "Receive image";
                const status = document.createElement("span");
                row.append(button, status); this._encryptedPanel.append(row);
                const receive = async () => {
                    button.disabled = true;
                    let localUrls = [];
                    try {
                        const blob = await receiveEncrypted(entry.file);
                        const preview = entry.preview === entry.file ? blob : await receiveEncrypted(entry.preview);
                        if (this._encryptedGeneration !== generation) return;
                        const downloadUrl = URL.createObjectURL(blob), previewUrl = URL.createObjectURL(preview);
                        localUrls = [downloadUrl, previewUrl];
                        this._encryptedUrls.push(...localUrls);
                        const img = document.createElement("img"); img.src = previewUrl;
                        img.style.cssText = "display:block;flex:1 1 0;width:100%;height:0;min-height:0;object-fit:contain";
                        const link = document.createElement("a"); link.href = downloadUrl;
                        link.download = entry.filename; link.textContent = `Download ${entry.filename}`;
                        link.style.cssText = "flex:0 0 auto;overflow:hidden;white-space:nowrap;text-overflow:ellipsis";
                        row.replaceChildren(img, link);
                        if (message.ls_download?.[0] === true) link.click();
                        // The browser now owns the bytes; its link remains available for retries.
                        await acknowledge(entry.file);
                        if (entry.preview !== entry.file) await acknowledge(entry.preview);
                    } catch (error) {
                        if (!localUrls.length) { status.textContent = ` ${error.message}`; button.disabled = false; }
                        else console.warn("Encrypted cleanup deferred", error);
                    }
                };
                button.onclick = receive;
                void receive();
            }
        };
        const removed = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            this._encryptedGeneration = (this._encryptedGeneration || 0) + 1;
            for (const url of this._encryptedUrls || []) URL.revokeObjectURL(url);
            removed?.apply(this, arguments);
        };
    },
});
