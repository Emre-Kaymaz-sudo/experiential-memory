"use strict";

const { ItemView, Notice, Plugin } = require("obsidian");

const VIEW = "katmanli-grafik";
const LAYOUTS = [
    { root: "notes/Experience Memory/", anchor: "message",
        layers: { Sources: "source", Episodes: "episode", Interpretations: "interpretation" } },
    { root: "notes/Kendimi Tanıma/", anchor: "mesaj",
        layers: { Kaynaklar: "source", Deneyimler: "episode", "Çıkarımlar": "interpretation" } },
];
const MANAGED = /^db-[kdc]-[0-9a-f-]+$/;
const MEMBER = /^- \[\[([^\n#|[\]]+\/(db-k-[0-9a-f-]+))#\^(message|mesaj)\|(?:User message|Kullanıcı mesajı)\]\] %%db-member [0-9TZ:.-]+%%$/gm;
const RINGS = [
    { label: "Affect", aliases: ["Duygulanım"], radius: .22, color: "rose" },
    { label: "Memory and association", aliases: ["Memory", "Association", "Subjective component",
        "Bellek ve çağrışım", "Bellek", "Çağrışım", "Öznel bileşen"], radius: .32, color: "amethyst" },
    { label: "Threshold of consciousness", radius: .42, color: "slate", boundary: true },
    { label: "Intuition", aliases: ["Sezgi"], radius: .50, color: "blue" },
    { label: "Valuation", aliases: ["Değer biçme"], radius: .59, color: "amber" },
    { label: "Thinking", aliases: ["Düşünme"], radius: .68, color: "sage" },
    { label: "Sensation", aliases: ["Duyum"], radius: .77, color: "teal" },
];
const UNASSIGNED = { radius: .84, color: "slate" };
const TAU = Math.PI * 2;
const CONTEXT_HEADINGS = new Set(["Related Obsidian notes", "İlgili Obsidian notları"]);
const DOCUMENT_INDEXES = new Set(LAYOUTS.flatMap(({ root }) =>
    [root + "Note-backed experiences.md", root + "Not kaynaklı deneyimler.md"]));

function normalized(text) {
    return String(text || "").trim().toLowerCase().normalize("NFD").replace(/\u0307/g, "").replace(/ı/g, "i");
}

function ringFor(label) {
    const key = normalized(label);
    return RINGS.find(ring => !ring.boundary &&
        [ring.label, ...ring.aliases].some(alias => normalized(alias) === key)) || UNASSIGNED;
}

function noteRing(properties) {
    return ringFor(properties?.experience_ring ?? properties?.deneyim_halkasi);
}

function countLabel(count, singular, plural = singular + "s") {
    return count.toLocaleString("en") + " " + (count === 1 ? singular : plural);
}

function recordLayout(path) {
    return LAYOUTS.find(layout => path.startsWith(layout.root));
}

function classify(file) {
    const layout = recordLayout(file.path);
    if (!layout || !MANAGED.test(file.basename)) return null;
    const [folder, name, extra] = file.path.slice(layout.root.length).split("/");
    return !extra && name === file.basename + ".md" ? layout.layers[folder] || null : null;
}

function parseNote(text, file, type) {
    const match = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n/);
    const raw = match?.[1].match(/^db_record: (.+)$/m);
    if (!raw || !/^visibility: "private"$/m.test(match[1]) || !/^remote_allowed: false$/m.test(match[1])) return null;
    let data;
    try {
        data = JSON.parse(raw[1]);
    } catch {
        return null;
    }
    if (data?.schema !== 1 || data.project !== "deneyim-bellegi" || data.type !== type || data.id !== file.basename) return null;
    if (type === "source") {
        const anchor = recordLayout(file.path).anchor;
        if (data.speaker !== "user" || typeof data.text !== "string" || typeof data.sent_at !== "string" ||
            !new RegExp("^\\^" + anchor + "[ \\t]*\\r?$", "m").test(text)) return null;
        data.openRef = file.path + "#^" + anchor;
    }
    if (type === "episode") {
        if (typeof data.episode_id !== "string" || typeof data.title !== "string") return null;
        const members = [...text.replace(/\r\n/g, "\n").matchAll(MEMBER)].filter(([, path, id, anchor]) =>
            classify({ path: path + ".md", basename: id }) === "source" &&
            recordLayout(path).anchor === anchor);
        data.source_ids = members.map(row => row[2]);
        data.memberPaths = new Set(members.map(row => row[1] + ".md"));
    }
    if (type === "interpretation" && (data.author !== "model" || data.status !== "hypothesis" ||
        !Array.isArray(data.source_ids) || typeof data.text !== "string")) return null;
    return { ...data, file };
}

function collectVaultNotes(records, cache) {
    const notes = new Map();
    for (const episode of records.filter(record => record.type === "episode")) {
        const metadata = cache.getFileCache(episode.file);
        const headings = metadata?.headings || [];
        const start = headings.find(heading => heading.level === 2 && CONTEXT_HEADINGS.has(heading.heading));
        if (!start) continue;
        const firstLine = start.position.start.line;
        const end = headings.find(heading => heading.level <= 2 && heading.position.start.line > firstLine);
        const lastLine = end?.position.start.line ?? Infinity;
        for (const link of metadata.links || []) {
            const line = link.position.start.line;
            if (line <= firstLine || line >= lastLine) continue;
            const file = cache.getFirstLinkpathDest(link.link.split("#")[0], episode.file.path);
            if (file?.extension !== "md" || classify(file)) continue;
            const properties = cache.getFileCache(file)?.frontmatter;
            const ring = noteRing(properties);
            if (ring === UNASSIGNED) continue;
            if (!notes.has(file.path)) {
                const title = properties.graph_title ?? properties.deneyim_grafik_adi;
                const explanation = properties.ring_explanation ?? properties.deneyim_islevi;
                notes.set(file.path, { file, ring, title: typeof title === "string" && title.trim() || file.basename,
                    explanation: typeof explanation === "string" && explanation.trim(), episodeIds: new Set() });
            }
            notes.get(file.path).episodeIds.add(episode.episode_id);
        }
    }
    return [...notes.values()].sort((a, b) => a.title.localeCompare(b.title, "en") || a.file.path.localeCompare(b.file.path));
}

async function collectDocumentEvidence(vault, registry, records, vaultNotes, used) {
    let entries;
    try {
        const text = await vault.cachedRead(registry);
        const header = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n/)?.[1];
        if (!header || !/^project: deneyim-bellegi\r?$/m.test(header) ||
            !/^visibility: private\r?$/m.test(header) || !/^remote_allowed: false\r?$/m.test(header)) return new Set();
        entries = JSON.parse(text.match(/^```json (?:experience-evidence|deneyim-belge-dizini)\r?\n([\s\S]*?)^```\r?$/m)?.[1] || "null");
    } catch {
        return new Set();
    }
    if (!Array.isArray(entries)) return new Set();
    const episodes = new Set(records.filter(r => r.type === "episode" && !r.documentEvidence).map(r => r.episode_id));
    const notes = new Map(vaultNotes.map(n => [n.file.path, n]));
    const watchedPaths = new Set();
    const readings = await Promise.all(entries.map(async (entry) => {
        if (!entry || typeof entry.id !== "string" || !/^[a-z0-9-]+$/.test(entry.id) ||
            typeof entry.title !== "string" || !entry.title.trim() || typeof entry.reading !== "string" ||
            !entry.reading.trim() || ringFor(entry.ring) === UNASSIGNED || !Array.isArray(entry.sources)) return null;
        const sources = await Promise.all(entry.sources.map(async (source) => {
            if (!source || typeof source.path !== "string" || /[:\\\0]/.test(source.path) ||
                source.path.split("/").some(part => !part || part.startsWith(".")) ||
                typeof source.excerpt !== "string" || !source.excerpt.trim() || DOCUMENT_INDEXES.has(source.path)) return null;
            watchedPaths.add(source.path);
            const file = vault.getAbstractFileByPath(source.path);
            if (file?.extension !== "md" || classify(file)) return null;
            try {
                const body = (await vault.cachedRead(file)).replace(/^\uFEFF/, "").replace(/\r\n/g, "\n")
                    .replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, "");
                if (!body.includes(source.excerpt)) return null;
            } catch {
                return null;
            }
            return { file, excerpt: source.excerpt, heading: typeof source.heading === "string" && !/[|\[\]]/.test(source.heading) ? source.heading : "" };
        }));
        return { entry, sources: sources.filter(Boolean), complete: sources.every(Boolean) };
    }));
    for (const result of readings) {
        if (!result?.sources.length) continue;
        const { entry, sources } = result;
        const id = entry.episode || "belge:" + entry.id;
        if ((entry.episode && !episodes.has(id)) || used.has(entry.id)) continue;
        used.add(entry.id);
        if (!entry.episode) {
            records.push({ type: "episode", id, episode_id: id, title: entry.title, file: registry,
                source_ids: [], documentEvidence: true, openRef: registry.path + "#" + entry.title });
        }
        for (const source of sources) {
            const { file } = source;
            let note = notes.get(file.path);
            if (!note) {
                note = { file, ring: ringFor(entry.ring), title: file.basename, episodeIds: new Set() };
                notes.set(file.path, note);
                vaultNotes.push(note);
            }
            note.episodeIds.add(id);
            note.documentEvidence ||= [];
            note.documentEvidence.push({ ...source, id, title: entry.title, ring: ringFor(entry.ring).label,
                reading: result.complete ? entry.reading : null });
        }
    }
    return watchedPaths;
}

function addVaultNotes(vaultNotes, groups, nodes, edges) {
    for (const record of vaultNotes) {
        const episodes = [...record.episodeIds].map(id => groups.get(id)).filter(Boolean);
        if (!episodes.length) continue;
        const { ring } = record;
        const direction = episodes.reduce((sum, { main }) => ({
            x: sum.x + Math.cos(main.angle), y: sum.y + Math.sin(main.angle),
        }), { x: 0, y: 0 });
        const mean = Math.hypot(direction.x, direction.y) > 1e-6
            ? Math.atan2(direction.y, direction.x) : episodes[0].main.angle;
        const occupied = nodes.filter(node => node.radius === ring.radius);
        const spacing = Math.min(.24, TAU / (occupied.length + 3));
        const maxOffset = Math.ceil(Math.PI / spacing);
        let angle = mean;
        for (let i = 0; i <= 2 * maxOffset; i++) {
            const offset = i === 0 ? 0 : Math.ceil(i / 2) * (i % 2 ? 1 : -1) * spacing;
            angle = mean + offset;
            if (occupied.every(node => Math.acos(Math.max(-1, Math.min(1, Math.cos(node.angle - angle)))) > spacing * .8)) break;
        }
        const note = { type: "note", key: "note:" + record.file.path, title: record.title, record,
            angle, radius: ring.radius, color: ring.color };
        nodes.push(note);
        for (const group of episodes) {
            group.notes.push(note);
            edges.push({ from: group.main, to: note, kind: "context" });
        }
    }
}

function buildGraph(records, vaultNotes = []) {
    const current = new Map();
    for (const record of records.filter(r => r.type === "source")) {
        const key = record.thread_id + "/" + record.message_id;
        const old = current.get(key);
        if (!old || String(record.created_at).localeCompare(String(old.created_at)) > 0 ||
            (record.created_at === old.created_at && record.id > old.id)) current.set(key, record);
    }
    const sources = new Map([...current.values()].map(record => [record.id, record]));
    const readings = records.filter(r => r.type === "interpretation" && r.source_ids.length &&
        r.source_ids.every(id => sources.has(id)));
    const episodes = records.filter(r => r.type === "episode").sort((a, b) => a.title.localeCompare(b.title, "en"));
    const nodes = [], edges = [], groups = new Map(), byCriterion = new Map();
    for (const [i, episode] of episodes.entries()) {
        const angle = TAU * i / episodes.length - Math.PI / 2;
        const sector = TAU / episodes.length;
        const main = { type: "episode", record: episode, key: episode.id, angle, radius: .90, color: "ink", title: episode.title };
        nodes.push(main);
        const members = [...new Set(episode.source_ids)].map(id => sources.get(id))
            .filter(record => record && episode.memberPaths.has(record.file.path))
            .sort((a, b) => a.sent_at.localeCompare(b.sent_at));
        const memberIds = new Set(members.map(r => r.id));
        const interpretations = readings.filter(row => row.episode_id === episode.episode_id && memberIds.has(row.source_ids[0]));
        const nested = new Map();
        const arc = (index, count) => Math.min(sector * .68, .52) * ((index + .5) / count - .5);
        const provenance = members.map((record, j) => {
            const id = record.id;
            const source = { type: "source", record, key: episode.id + "/" + id, angle: angle + arc(j, members.length),
                radius: 1.02, color: "teal", title: "User message " + (j + 1) };
            nodes.push(source);
            edges.push({ from: main, to: source, kind: "source" });
            nested.set(id, source);
            return source;
        });
        const model = interpretations.map((record, j) => {
            const ring = ringFor(record.ring);
            const hypothesis = { type: "interpretation", record, key: record.id, angle: angle + arc(j, interpretations.length),
                radius: ring.radius, color: ring.color, title: "Model hypothesis" };
            nodes.push(hypothesis);
            edges.push({ from: main, to: hypothesis, kind: "reading" });
            const peers = record.criterion && byCriterion.get(record.criterion) || [];
            for (const peer of peers) {
                if (peer.record.episode_id !== record.episode_id && peer.record.source_ids[0] !== record.source_ids[0]) {
                    edges.push({ from: peer, to: hypothesis, kind: "criterion", label: record.criterion });
                }
            }
            if (record.criterion) byCriterion.set(record.criterion, [...peers, hypothesis]);
            return hypothesis;
        });
        groups.set(episode.episode_id, { main, provenance, model, nested, notes: [] });
    }
    for (const group of groups.values()) {
        for (const hypothesis of group.model) {
            for (const sourceId of hypothesis.record.source_ids) {
                const local = group.nested.get(sourceId);
                const source = local || nodes.find(n => n.type === "source" && n.record.id === sourceId);
                if (source) edges.push({ from: hypothesis, to: source, kind: "evidence" });
            }
        }
    }
    addVaultNotes(vaultNotes, groups, nodes, edges);
    return { nodes, edges, groups };
}

function buildVaultNetwork(files, graph, cache) {
    const byPath = new Map(graph.nodes.filter(node => !node.record.documentEvidence || node.type !== "episode").map(node => [node.record.file.path, node]));
    const all = new Map(), links = [], neighbors = new Map();
    const sorted = [...files].sort((a,b) => a.path.localeCompare(b.path, "en"));
    for (const [i,file] of sorted.entries()) {
        const ring = noteRing(cache.getFileCache(file)?.frontmatter);
        const angle = TAU * (i + .5) / sorted.length - Math.PI / 2;
        const node = byPath.get(file.path) || { type: "vault", key: "vault:" + file.path,
            title: file.basename, record: {file, ring}, angle,
            radius: ring === UNASSIGNED ? 1.065 + .15 * ((i * .618033989) % 1) : ring.radius };
        all.set(file.path,node);
        neighbors.set(file.path,new Set());
    }
    for (const [src,dests] of Object.entries(cache.resolvedLinks)) {
        if (!all.has(src)) continue;
        for (const dst of Object.keys(dests)) {
            if (!all.has(dst) || src === dst) continue;
            links.push([all.get(src),all.get(dst)]);
            neighbors.get(src).add(dst);
            neighbors.get(dst).add(src);
        }
    }
    return {all,links,neighbors};
}

function element(parent, tag, cls, text) {
    const item = parent.ownerDocument.createElement(tag);
    if (cls) item.className = cls;
    if (text) item.textContent = text;
    parent.append(item);
    return item;
}

function button(parent, cls, text, action) {
    const item = element(parent, "button", cls, text);
    item.type = "button";
    item.addEventListener("click", action);
    return item;
}

function dateLabel(value) {
    const time = new Date(value);
    return Number.isFinite(time.getTime()) ? time.toLocaleString("en", { dateStyle: "medium", timeStyle: "short" }) : "";
}

class LayerGraphView extends ItemView {
    getViewType() { return VIEW; }
    getDisplayText() { return "Layered Experience Graph"; }
    getIcon() { return "orbit"; }

    async onOpen() {
        this.closed = false;
        this.showVault = true;
        this.graph = buildGraph([]);
        this.selected = null;
        this.ticks = 0;
        this.contentEl.replaceChildren();
        this.contentEl.classList.add("kg-view");
        this.win = this.contentEl.ownerDocument.defaultView;

        const header = element(this.contentEl, "header", "kg-header");
        const title = element(header, "div", "");
        element(title, "h1", "", "Experience graph");
        this.counts = element(title, "p", "", "Loading records…");
        const controls = element(header, "div", "kg-controls");
        this.toggle = button(controls, "kg-toggle", "Vault network", () => {
            this.showVault = !this.showVault;
            this.toggle.setAttribute("aria-pressed", String(this.showVault));
            this.draw();
        });
        this.toggle.setAttribute("aria-pressed", "true");
        button(controls, "", "Standard graph", () => this.leaf.setViewState({ type: "graph", active: true }));

        const body = element(this.contentEl, "div", "kg-body");
        this.stage = element(body, "div", "kg-stage");
        this.canvas = element(this.stage, "canvas", "kg-canvas");
        this.canvas.setAttribute("aria-hidden", "true");
        this.points = element(this.stage, "div", "kg-points");
        this.stageHint = element(this.stage, "p", "kg-stage-hint");
        const panel = element(body, "aside", "kg-panel");
        this.search = element(panel,"input","kg-search");
        this.search.type = "search";
        this.search.placeholder = "Search vault notes…";
        this.search.setAttribute("aria-label","Search all vault notes");
        this.results = element(panel,"div","kg-results");
        this.search.addEventListener("input", () => this.searchNotes());
        this.canvas.addEventListener("click", event => {
            if (!this.showVault || !this.screenPoints) return;
            const box = this.canvas.getBoundingClientRect();
            let best = null, distance = 49;
            for (const [node,pos] of this.screenPoints) {
                const d = (event.clientX-box.left-pos.x)**2 + (event.clientY-box.top-pos.y)**2;
                if (d < distance) {distance = d; best = node;}
            }
            if (best) this.select(best);
        });
        this.detail = element(panel, "section", "kg-detail");
        const key = element(panel, "section", "kg-key");
        element(key, "h2", "", "From the center outward");
        const legend = element(key, "ol", "kg-rings");
        for (const ring of RINGS) {
            const row = element(legend, "li", ring.boundary ? "kg-threshold" : "");
            row.dataset.tone = ring.color;
            element(row, "span", "kg-swatch");
            element(row, "span", "", ring.label);
        }
        const kinds = element(key, "ul", "kg-kinds");
        for (const [cls, name] of [["episode", "Experience"], ["hypothesis", "Model hypothesis"], ["source", "Original message"], ["note", "Linked Obsidian note"], ["link", "Shared decision criterion"]]) {
            const row = element(kinds, "li", "");
            element(row, "span", "kg-symbol kg-" + cls);
            element(row, "span", "", name);
        }
        this.observer = new this.win.ResizeObserver(() => this.draw());
        this.observer.observe(this.stage);
        const refresh = () => {
            this.win.clearTimeout(this.refreshTimer);
            this.refreshTimer = this.win.setTimeout(() => this.refresh(), 180);
        };
        for (const event of ["create", "delete", "rename"]) {
            this.registerEvent(this.app.vault.on(event, refresh));
        }
        const cache = this.app.metadataCache;
        this.registerEvent(cache.on("changed", (file, _, metadata) => {
            if (classify(file) || noteRing(metadata.frontmatter) !== UNASSIGNED ||
                DOCUMENT_INDEXES.has(file.path) || this.documentPaths?.has(file.path) ||
                this.graph.nodes.some(node => node.type === "note" && node.record.file.path === file.path)) refresh();
        }));
        this.registerEvent(cache.on("resolved", refresh));
        await this.refresh();
    }

    async onClose() {
        this.closed = true;
        this.observer?.disconnect();
        this.win?.clearTimeout(this.refreshTimer);
    }

    async refresh() {
        const version = ++this.ticks;
        const files = this.app.vault.getMarkdownFiles();
        const managed = files.filter(classify);
        const sourceData = await Promise.all(managed.map(async file => {
            try {
                return parseNote(await this.app.vault.cachedRead(file), file, classify(file));
            } catch {
                return null;
            }
        }));
        if (this.closed || version !== this.ticks) return;
        const uniqueRecords = new Map();
        for (const record of sourceData.filter(Boolean)) {
            // A copied managed ID in two layouts has no unique source file.
            uniqueRecords.set(record.id, uniqueRecords.has(record.id) ? null : record);
        }
        const records = [...uniqueRecords.values()].filter(Boolean);
        const vaultNotes = collectVaultNotes(records, this.app.metadataCache);
        const documentPaths = new Set();
        const usedIds = new Set();
        for (const path of DOCUMENT_INDEXES) {
            const index = this.app.vault.getAbstractFileByPath(path);
            if (index?.extension !== "md") continue;
            const paths = await collectDocumentEvidence(this.app.vault, index, records, vaultNotes, usedIds);
            for (const source of paths) documentPaths.add(source);
        }
        if (this.closed || version !== this.ticks) return;
        this.documentPaths = documentPaths;
        this.graph = buildGraph(records, vaultNotes);
        this.network = buildVaultNetwork(files,this.graph,this.app.metadataCache);
        this.selected = this.graph.nodes.find(node => node.key === this.selected?.key) || this.network.all.get(this.selected?.record.file.path) || null;
        const counts = this.graph.nodes.reduce((sum, node) => ({ ...sum, [node.type]: sum[node.type] + 1 }),
            { episode: 0, source: 0, interpretation: 0, note: 0 });
        const uniqueSources = new Set(this.graph.nodes.filter(node => node.type === "source").map(node => node.record.id));
        this.counts.textContent = [countLabel(counts.episode, "experience"), countLabel(uniqueSources.size, "source"),
            countLabel(counts.interpretation, "hypothesis", "hypotheses"), countLabel(counts.note, "linked note"),
            countLabel(files.length, "vault note")].join(" · ");
        this.searchNotes();
        this.renderPoints();
        this.renderDetail();
        this.draw();
    }

    renderPoints() {
        this.points.replaceChildren();
        for (const node of this.graph.nodes) {
            const item = button(this.points, "kg-node kg-node-" + node.type, "", () => this.select(node));
            item.dataset.tone = node.color;
            const label = node.type === "note" ? node.title + " · " + node.record.ring.label : node.title;
            item.title = label;
            item.setAttribute("aria-label", label);
            if (node.type === "episode" || node.type === "note") element(item, "span", "kg-node-name", node.title);
            node.element = item;
        }
    }

    select(node) {
        this.selected = node;
        this.renderDetail();
        this.draw();
    }

    openNode(node) {
        const path = node.record.file.path;
        const ref = node.record.openRef || path;
        return this.app.workspace.openLinkText(ref, path, true);
    }

    searchNotes() {
        this.results.replaceChildren();
        const query = normalized(this.search.value);
        if (!query || !this.network) return;
        const searchable = [...this.network.all.values(), ...this.graph.nodes.filter(node =>
            node.type === "episode" && node.record.documentEvidence)];
        const matches = searchable.filter(node => normalized(node.title).includes(query) ||
            (!(node.type === "episode" && node.record.documentEvidence) && normalized(node.record.file.path).includes(query)));
        element(this.results,"small","",countLabel(matches.length, "match", "matches"));
        this.listFiles(this.results,matches);
    }

    listFiles(parent, nodes) {
        let start = 0;
        const more = () => {
            for (const node of nodes.slice(start,start+20)) {
                const label = node.type === "episode" && node.record.documentEvidence ? node.title : node.record.file.path.replace(/\.md$/, "");
                const item = button(parent,"kg-related",label,() => {
                    this.search.value = "";
                    this.results.replaceChildren();
                    this.select(node);
                });
                item.title = node.record.file.path;
            }
            start += 20;
            if (start < nodes.length) {
                const next = button(parent,"kg-related","Show more notes",() => {next.remove();more();});
            }
        };
        more();
    }

    renderDetail() {
        this.detail.replaceChildren();
        const selected = this.selected;
        if (!selected) {
            element(this.detail, "h2", "", "Select an experience");
            element(this.detail, "p", "", "Select an experience by name, or select a square to read its source note.");
            const notes = this.graph.nodes.filter(node => node.type === "note");
            if (notes.length) {
                const browser = element(this.detail, "details", "kg-note-browser");
                element(browser, "summary", "", "Linked Obsidian notes");
                for (const { label } of RINGS) {
                    const items = notes.filter(node => node.record.ring.label === label);
                    if (!items.length) continue;
                    element(browser, "h3", "", label);
                    for (const node of items) button(browser, "kg-related", node.title, () => this.select(node));
                }
            }
            const pair = this.graph.edges.find(edge => edge.kind === "criterion");
            if (pair) button(this.detail, "kg-related", "Explore a shared criterion", () => this.select(pair.from));
            return;
        }
        const record = selected.record;
        element(this.detail, "h2", "", selected.title);
        button(this.detail, "kg-clear", "Clear selection", () => this.select(null));
        if (selected.type === "source") element(this.detail, "p", "kg-detail-time", dateLabel(record.sent_at));
        if (selected.type === "interpretation") {
            element(this.detail, "p", "kg-detail-time", [ringFor(record.ring).label, dateLabel(record.created_at)].filter(Boolean).join(" · "));
            element(this.detail, "p", "kg-reading-text", record.text);
        }
        button(this.detail, "kg-open", selected.type === "source" ? "Open original message" : "Open Obsidian note", () => this.openNode(selected));
        if (selected.type === "episode" && record.documentEvidence) {
            element(this.detail, "p", "kg-detail-time", "Experience supported by a note");
        }
        const adjacent = this.network?.neighbors.get(record.file.path);
        if (adjacent) {
            const details = element(this.detail,"details","kg-note-browser");
            details.open = selected.type === "vault";
            element(details,"summary","",countLabel(adjacent.size, "linked vault note"));
            this.listFiles(details,[...adjacent].sort().map(path => this.network.all.get(path)));
        }
        if (selected.type === "vault") {
            element(this.detail,"p","kg-detail-time",record.ring.label || "No ring assigned");
            return;
        }
        if (selected.type === "note") {
            const role = element(this.detail, "p", "kg-note-role", record.ring.label + " · Obsidian note");
            role.dataset.tone = selected.color;
            if (record.explanation) element(this.detail, "p", "kg-reading-text", record.explanation);
            for (const evidence of record.documentEvidence || []) {
                element(this.detail, "h3", "", "Note evidence · " + evidence.title);
                element(this.detail, "p", "kg-reading-text", evidence.excerpt);
                if (evidence.reading) {
                    element(this.detail, "p", "kg-detail-time", evidence.ring + " · Model interpretation");
                    element(this.detail, "p", "kg-reading-text", evidence.reading);
                } else {
                    element(this.detail, "p", "kg-detail-time", "Another passage cited for this interpretation could not be verified.");
                }
                button(this.detail, "kg-related", "Open source passage", () => {
                    const ref = record.file.path + (evidence.heading ? "#" + evidence.heading : "");
                    return this.app.workspace.openLinkText(ref, record.file.path, true);
                });
            }
            const related = element(this.detail, "div", "kg-detail-links");
            element(related, "h3", "", "Linked experiences");
            for (const id of record.episodeIds) {
                const episode = this.graph.groups.get(id)?.main;
                if (episode) button(related, "kg-related", episode.title, () => this.select(episode));
            }
            return;
        }
        const group = this.graph.groups.get(record.episode_id) || [...this.graph.groups.values()].find(g => g.provenance.includes(selected));
        const connected = selected.type === "episode" ? [...group.model, ...group.provenance] :
            [group?.main, ...this.graph.edges.filter(e => e.from === selected && e.kind === "evidence").map(e => e.to)].filter(Boolean);
        if (connected.length) {
            const list = element(this.detail, "div", "kg-detail-links");
            for (const node of connected) button(list, "kg-related", node.title, () => this.select(node));
        }
        if (selected.type === "episode" && group.notes.length) {
            const notes = element(this.detail, "div", "kg-detail-links");
            element(notes, "h3", "", "Linked Obsidian notes");
            for (const note of group.notes) {
                button(notes, "kg-related", note.title + " · " + note.record.ring.label, () => this.select(note));
            }
        }
        const peers = this.graph.edges.filter(e => e.kind === "criterion" && (e.from === selected || e.to === selected));
        for (const edge of peers) {
            const peer = edge.from === selected ? edge.to : edge.from;
            const other = this.graph.groups.get(peer.record.episode_id).main;
            element(this.detail, "p", "kg-criterion", edge.label);
            button(this.detail, "kg-related", other.title, () => this.select(other));
        }
    }

    draw() {
        if (this.closed || !this.canvas || !this.graph) return;
        const width = this.stage.clientWidth, height = this.stage.clientHeight;
        if (!width || !height) return;
        const ctx = this.canvas.getContext("2d");
        const ratio = this.win.devicePixelRatio || 1;
        this.canvas.width = Math.round(width * ratio);
        this.canvas.height = Math.round(height * ratio);
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        const style = this.win.getComputedStyle(this.contentEl);
        const get = key => style.getPropertyValue("--kg-" + key).trim();
        const center = { x: width / 2, y: height / 2 - 5 };
        const unit = Math.min(width * .40, (height - 56) * .415);
        if (unit <= 0) return;
        const position = node => ({
            x: center.x + Math.cos(node.angle) * node.radius * unit,
            y: center.y + Math.sin(node.angle) * node.radius * unit,
        });
        const circle = (x, y, r) => {
            ctx.beginPath();
            ctx.arc(x, y, r, 0, TAU);
        };

        this.screenPoints = new Map();
        if (this.showVault && this.network) {
            for (const node of this.network.all.values()) this.screenPoints.set(node,position(node));
            const focus = this.network.all.get(this.selected?.record.file.path);
            const drawLinks = (highlight) => {
                ctx.beginPath();
                for (const [a,b] of this.network.links) {
                    if (highlight && a !== focus && b !== focus) continue;
                    const from = this.screenPoints.get(a), to = this.screenPoints.get(b);
                    ctx.moveTo(from.x,from.y); ctx.lineTo(to.x,to.y);
                }
                ctx.strokeStyle = get(highlight ? "teal" : "slate");
                ctx.globalAlpha = highlight ? .8 : .045;
                ctx.stroke();
            };
            ctx.save();
            drawLinks(false);
            if (focus) drawLinks(true);
            ctx.restore();
            for (const [node,pos] of this.screenPoints) {
                if (node.type !== "vault") continue;
                ctx.fillStyle = get(node === focus ? "ink" : node.record.ring.color);
                circle(pos.x,pos.y,node === focus ? 5 : 1.35);
                ctx.fill();
            }
        }
        for (const ring of [...RINGS, { radius: 1.02, color: "teal", provenance: true }]) {
            ctx.save();
            ctx.strokeStyle = get(ring.color);
            ctx.globalAlpha = ring.boundary ? .6 : .29;
            if (ring.boundary || ring.provenance) ctx.setLineDash([3, 6]);
            circle(center.x, center.y, unit * ring.radius);
            ctx.stroke();
            ctx.restore();
        }
        const primary = this.selected?.record.episode_id ||
            [...this.graph.groups].find(([, group]) => group.provenance.includes(this.selected))?.[0];
        const edges = this.graph.edges;
        for (const edge of edges) {
            const a = position(edge.from), b = position(edge.to);
            const related = !this.selected || [edge.from, edge.to].includes(this.selected) ||
                (primary && [edge.from.record.episode_id, edge.to.record.episode_id].includes(primary));
            ctx.save();
            const isContext = edge.kind === "context";
            ctx.globalAlpha = related ? (edge.kind === "criterion" || isContext && this.selected ? .95 : .65) : .15;
            ctx.strokeStyle = get(edge.kind === "criterion" ? "amber" :
                edge.kind === "reading" || isContext ? edge.to.color : "teal");
            ctx.lineWidth = edge.kind === "criterion" || isContext && this.selected ? 1.7 : 1;
            if (edge.kind === "criterion") ctx.setLineDash([4, 5]);
            if (edge.kind === "evidence") ctx.setLineDash([2, 4]);
            if (isContext) ctx.setLineDash([1, 3]);
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            if (edge.kind === "criterion") {
                const theta = Math.atan2(a.y + b.y - 2 * center.y, a.x + b.x - 2 * center.x);
                const bend = position({ radius: .78, angle: theta });
                ctx.quadraticCurveTo(bend.x, bend.y, b.x, b.y);
            } else {
                ctx.lineTo(b.x, b.y);
            }
            ctx.stroke();
            ctx.restore();
        }
        // The innermost region is intentionally empty of user records.
        circle(center.x, center.y, unit * .132);
        ctx.fillStyle = get("core");
        ctx.fill();
        ctx.strokeStyle = get("border");
        ctx.stroke();
        ctx.fillStyle = get("muted");
        ctx.font = (unit < 220 ? "10" : "11") + "px " + style.fontFamily;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("Center", center.x, center.y);

        for (const node of this.graph.nodes) {
            const point = position(node);
            node.element.style.left = point.x + "px";
            node.element.style.top = point.y + "px";
            node.element.dataset.selected = String(node === this.selected);
            const prefersLeft = Math.cos(node.angle) <= -.3;
            const labelSpace = Math.min(214, this.contentEl.clientWidth * .18) + 22;
            const available = prefersLeft ? point.x : width - point.x;
            node.element.dataset.side = available >= labelSpace ? (prefersLeft ? "left" : "right") :
                (point.y > center.y ? "below" : "above");
        }
        this.stageHint.textContent = this.showVault && this.network
            ? countLabel(this.network.all.size, "note") + " · " + countLabel(this.network.links.length, "directed link")
            : "";
    }
}

module.exports = class LayerGraphPlugin extends Plugin {
    onload() {
        this.registerView(VIEW, leaf => new LayerGraphView(leaf));
        this.addRibbonIcon("orbit", "Layered Experience Graph", () => this.activate());
        this.addCommand({ id: "ac", name: "Open", callback: () => this.activate() });
        this.app.workspace.onLayoutReady(async () => {
            const state = await this.loadData();
            if (!state?.opened && this.app.workspace.getLeavesOfType("graph").length) await this.activate();
        });
        this.registerObsidianProtocolHandler(VIEW, params => {
            if (params.vault && params.vault !== this.app.vault.getName()) return;
            return this.activate();
        });
    }

    async activate() {
        try {
            const workspace = this.app.workspace;
            let leaf = workspace.getLeavesOfType(VIEW)[0] || workspace.getLeavesOfType("graph")[0];
            if (!leaf) leaf = workspace.getLeaf("tab");
            if (leaf.getViewState().type !== VIEW) await leaf.setViewState({ type: VIEW, active: true });
            await workspace.revealLeaf(leaf);
            const state = await this.loadData();
            if (!state?.opened) await this.saveData({ ...state, opened: true });
        } catch {
            new Notice("Could not open the experience graph.");
        }
    }
};
