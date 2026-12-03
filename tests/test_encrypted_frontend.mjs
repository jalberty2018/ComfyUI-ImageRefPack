import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../web/encrypted.js", import.meta.url), "utf8")
    .replace(/^import .*;\r?\n/gm, "").replace(/^export /gm, "");

function fixture() {
    let extension;
    const calls = [], revoked = [], clicked = [];
    class Element {
        children = [];
        style = {};
        append(...items) { this.children.push(...items); }
        replaceChildren(...items) { this.children = items; }
        click() { clicked.push(this.download); }
    }
    let seq = 0;
    const context = vm.createContext({
        app: { registerExtension(value) { extension = value; } },
        api: {
            apiURL: (path) => `/proxy${path}`,
            async fetchApi(path, options) {
                calls.push({ path, options });
                return { ok: true, json: async () => ({ name: "lsenc/upload" }) };
            },
        },
        URLSearchParams, console,
        URL: { createObjectURL: () => `blob:${++seq}`, revokeObjectURL: (url) => revoked.push(url) },
        async fetch(path) {
            calls.push({ path });
            return { ok: true, blob: async () => ({ bytes: "image" }) };
        },
        document: { createElement: () => new Element() },
    });
    vm.runInContext(source, context);
    class Node { addDOMWidget() {} }
    extension.beforeRegisterNodeDef(Node, { name: "LSSaveImageEncrypt" });
    const node = new Node(); node.onNodeCreated();
    return { context, calls, revoked, clicked, node };
}

test("encrypted upload uses raw bytes and no normal upload endpoint", async () => {
    const f = fixture(), bytes = { raw: "image" };
    assert.equal(await f.context.uploadEncrypted(bytes), "lsenc/upload");
    assert.equal(f.calls[0].path, "/image_refpack/encrypted/upload");
    assert.equal(f.calls[0].options.body, bytes);
    assert.equal(f.calls[0].options.headers["Content-Type"], "application/octet-stream");
});

for (const download of [false, true]) {
    test(`save receives previews before acknowledging ciphertext, download=${download}`, async () => {
        const f = fixture();
        f.node.onExecuted({ ls_encrypted_images: [{ file: "lsenc/a", preview: "lsenc/b", filename: "test.exr" }], ls_download: [download] });
        await new Promise(setImmediate);
        assert.deepEqual(f.calls.map((c) => c.path), [
            "/proxy/image_refpack/encrypted/view?file=lsenc%2Fa",
            "/proxy/image_refpack/encrypted/view?file=lsenc%2Fb",
            "/image_refpack/encrypted/ack?file=lsenc%2Fa",
            "/image_refpack/encrypted/ack?file=lsenc%2Fb",
        ]);
        assert.deepEqual(f.clicked, download ? ["test.exr"] : []);
        assert.equal(f.node._encryptedPanel.children[0].children[1].download, "test.exr");
        f.node.onRemoved();
        assert.deepEqual(f.revoked, ["blob:1", "blob:2"]);
    });
}

test("failed transfer does not acknowledge/delete the server copy", async () => {
    const f = fixture();
    f.context.fetch = async () => ({ ok: false, text: async () => "Transfer interrupted" });
    f.node.onExecuted({ ls_encrypted_images: [{ file: "lsenc/a", preview: "lsenc/a", filename: "a.png" }] });
    await new Promise(setImmediate);
    assert.equal(f.calls.length, 0);
    const [button, status] = f.node._encryptedPanel.children[0].children;
    assert.equal(button.disabled, false);
    assert.match(status.textContent, /Transfer interrupted/);
});
