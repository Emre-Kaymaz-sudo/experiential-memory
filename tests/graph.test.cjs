"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..");
const pluginFile = path.join(root, "obsidian-plugin", "katmanli-grafik", "main.js");
const guide = fs.readFileSync(path.join(root, "docs", "obsidian.md"), "utf8");
const sourceText = guide.match(/^```markdown\n([\s\S]*?)^```$/m)[1];
const registryText = guide.match(/^````markdown\n([\s\S]*?)^````$/m)[1];
const notePath = "Atölye/Ekran kontrolü.md";
const registryPath = "notes/Kendimi Tanıma/Not kaynaklı deneyimler.md";

class ItemView {
    constructor(leaf) { this.leaf = leaf; }
}
class Plugin {
    registerView(type, create) { this.createView = create; }
    addRibbonIcon() {}
    addCommand(command) { this.openCommand = command; }
    registerObsidianProtocolHandler() {}
    async loadData() { return {}; }
    async saveData() {}
}

function loadPlugin() {
    const sandbox = {
        module: { exports: {} },
        require(name) {
            assert.equal(name, "obsidian");
            return { ItemView, Plugin };
        }
    };
    vm.runInNewContext(fs.readFileSync(pluginFile, "utf8"), sandbox, { filename: pluginFile });
    return new sandbox.module.exports();
}

function setup() {
    const texts = new Map([[notePath, sourceText], [registryPath, registryText]]);
    const files = [...texts.keys()].map(file => ({
        path: file, basename: path.posix.basename(file, ".md"), extension: "md"
    }));
    const vault = {
        getMarkdownFiles: () => files,
        getAbstractFileByPath: key => files.find(file => file.path === key),
        cachedRead: async file => texts.get(file.path)
    };
    const leaf = {
        type: "graph",
        getViewState() { return { type: this.type }; },
        async setViewState(state) { this.type = state.type; }
    };
    const workspace = {
        onLayoutReady() {},
        getLeavesOfType: type => type === leaf.type ? [leaf] : [],
        async revealLeaf(opened) { assert.equal(opened, leaf); }
    };
    const plugin = loadPlugin();
    plugin.app = { vault, workspace, metadataCache: { resolvedLinks: {}, getFileCache: () => ({}) } };
    plugin.onload();
    const view = plugin.createView(leaf);
    view.app = plugin.app;
    view.ticks = 0;
    view.counts = {};
    view.renderPoints = view.searchNotes = view.renderDetail = view.draw = () => {};
    return { plugin, leaf, view, texts };
}

test("the published example resolves to a note on the Duyum ring", async () => {
    const { plugin, leaf, view, texts } = setup();
    await plugin.openCommand.callback();
    assert.equal(leaf.type, "katmanli-grafik");
    await view.refresh();
    const group = view.graph.groups.get("belge:gun-isiginda-ekran");
    assert.ok(group);
    const record = group.notes[0].record;
    assert.equal(record.file.path, notePath);
    assert.equal(record.ring.label, "Duyum");
    assert.equal(record.documentEvidence[0].heading, "Ölçüm");
    assert.equal(view.graph.edges.filter(edge => edge.kind === "context").length, 1);
    texts.set(notePath, "# Changed");
    await view.refresh();
    assert.equal(view.graph.groups.size, 0);
    assert.equal(view.network.all.size, 2);
});

test("another project's evidence registry cannot establish an episode", async () => {
    const { view, texts } = setup();
    texts.set(registryPath, registryText.replace("project: deneyim-bellegi", "project: alternate"));
    await view.refresh();
    assert.equal(view.graph.groups.size, 0);
});
