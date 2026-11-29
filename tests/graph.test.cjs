"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..");
const pluginFile = path.join(root, "obsidian-plugin", "katmanli-grafik", "main.js");
const guide = fs.readFileSync(path.join(root, "docs", "obsidian.md"), "utf8").replace(/\r\n/g, "\n");
const sourceText = guide.match(/^```markdown\n([\s\S]*?)^```$/m)[1];
const registryText = guide.match(/^````markdown\n([\s\S]*?)^````$/m)[1];
const notePath = "Workshop/Display check.md";
const registryPath = "notes/Experience Memory/Note-backed experiences.md";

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

function setup(registry = registryPath, contents = registryText, additionalFiles = []) {
    const texts = new Map([[notePath, sourceText], [registry, contents], ...additionalFiles]);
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

test("the published example resolves to a note on the Sensation ring", async () => {
    const { plugin, leaf, view, texts } = setup();
    await plugin.openCommand.callback();
    assert.equal(leaf.type, "katmanli-grafik");
    await view.refresh();
    const group = view.graph.groups.get("belge:daylight-screen");
    assert.ok(group);
    const record = group.notes[0].record;
    assert.equal(record.file.path, notePath);
    assert.equal(record.ring.label, "Sensation");
    assert.equal(record.documentEvidence[0].heading, "Measurement");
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

test("older vault registries keep their evidence links and display English ring names", async () => {
    const legacyPath = "notes/Kendimi Tanıma/Not kaynaklı deneyimler.md";
    const legacy = registryText.replace("experience-evidence", "deneyim-belge-dizini").replace("Sensation", "Duyum");
    const { view } = setup(legacyPath, legacy);
    await view.refresh();
    const group = view.graph.groups.get("belge:daylight-screen");
    assert.equal(group.main.record.file.path, legacyPath);
    assert.equal(group.notes[0].record.ring.label, "Sensation");
    assert.equal(group.notes[0].record.documentEvidence[0].ring, "Sensation");
});

test("the same evidence entry appears only once when both registries exist", async () => {
    const legacyPath = "notes/Kendimi Tanıma/Not kaynaklı deneyimler.md";
    const { view } = setup(registryPath, registryText, [[legacyPath, registryText]]);
    await view.refresh();
    const notes = view.graph.groups.get("belge:daylight-screen").notes;
    assert.equal(notes.length, 1);
    assert.equal(notes[0].record.documentEvidence.length, 1);
});

for (const [layout, root, sources, episodes, anchor, label] of [
    ["English", "notes/Experience Memory", "Sources", "Episodes", "message", "User message"],
    ["legacy", "notes/Kendimi Tanıma", "Kaynaklar", "Deneyimler", "mesaj", "Kullanıcı mesajı"]
]) {
    test(layout + " source links open the exact user message", async () => {
        const sourcePath = root + "/" + sources + "/db-k-a";
        const episodePath = root + "/" + episodes + "/db-d-b";
        const at = "2025-02-03T12:00:00Z";
        const record = (metadata, content) => {
            const json = JSON.stringify({schema: 1, project: "deneyim-bellegi", ...metadata});
            return '---\nvisibility: "private"\nremote_allowed: false\ndb_record: ' + json + "\n---\n" + content;
        };
        const files = [
            [sourcePath + ".md", record({type: "source", id: "db-k-a", speaker: "user", text: "Check in daylight.",
                thread_id: "screens", message_id: "first", sent_at: at}, "^" + anchor + "\n")],
            [episodePath + ".md", record({type: "episode", id: "db-d-b", episode_id: "screens", title: "Display test"},
                "- [[" + sourcePath + "#^" + anchor + "|" + label + "]] %%db-member " + at + "%%\n")]
        ];
        const { view } = setup(registryPath, registryText, files);
        await view.refresh();
        const group = view.graph.groups.get("screens");
        assert.equal(group.provenance.length, 1);
        const target = sourcePath + ".md#^" + anchor;
        view.app.workspace.openLinkText = (ref, from) => {
            assert.equal(ref, target);
            assert.equal(from, sourcePath + ".md");
            return true;
        };
        assert.equal(view.openNode(group.provenance[0]), true);
        const otherFolder = layout === "English" ? "notes/Kendimi Tanıma/Kaynaklar" : "notes/Experience Memory/Sources";
        const otherAnchor = layout === "English" ? "mesaj" : "message";
        const copy = [otherFolder + "/db-k-a.md", files[0][1].replace("^" + anchor, "^" + otherAnchor)];
        const ambiguous = setup(registryPath, registryText, [...files, copy]).view;
        await ambiguous.refresh();
        assert.equal(ambiguous.graph.groups.get("screens").provenance.length, 0);
        const dangling = setup(registryPath, registryText, [files[1], copy]).view;
        await dangling.refresh();
        assert.equal(dangling.graph.groups.get("screens").provenance.length, 0);
    });
}
