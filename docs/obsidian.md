# Explore an experience in Obsidian

The **Layered Experience Graph** shows the sources behind an interpretation. Select a model hypothesis to read what the model inferred, open the original message, or follow a shared decision criterion to another experience.

![The graph connects a paper choice and a lens test through a shared decision criterion.](graph-preview.png)

The preview was rendered with the plugin’s JavaScript and CSS in a local Chromium test page that simulates the Obsidian workspace. All five experiences are fictional. The dashed amber line connects two decisions made by comparing samples under the same conditions.

## Install the desktop plugin

1. Copy the [plugin folder](../obsidian-plugin/katmanli-grafik) to `.obsidian/plugins/` inside your vault. The installed `katmanli-grafik/` folder should contain `manifest.json`, `main.js` and `styles.css`.
2. Open **Settings → Community plugins**, enable community plugins if prompted, refresh the list and enable **Layered Experience Graph**.
3. Select the orbit icon in the left ribbon or run **Layered Experience Graph: Open** from the command palette. **Standard graph** switches back to Obsidian’s built-in graph.

Filled circles represent experiences, hollow circles original messages, diamonds model hypotheses and squares linked notes. **Vault network** toggles the remaining vault notes and their links. A ring shows how the model interpreted a passage. Open the cited text to judge whether that reading fits.

## Link a passage from an existing note

Create the following two files in the same vault. This example shows how the graph can cite a note about screen legibility when there is no original chat message.

**`Workshop/Display check.md`**

```markdown
# Display check

## Measurement

In daylight, text on the second screen looked washed out.
```

**`notes/Experience Memory/Note-backed experiences.md`**

If the registry already exists, append the object to its JSON array. Each entry needs a unique `id`. Copy `excerpt` exactly from the note body and set `heading` to the heading you want to open.

````markdown
---
project: deneyim-bellegi
visibility: private
remote_allowed: false
---

# Note-backed experiences

## Checking a screen in daylight

```json experience-evidence
[
  {
    "id": "daylight-screen",
    "title": "Checking a screen in daylight",
    "ring": "Sensation",
    "reading": "The note describes legibility in terms of the light in which the screen was viewed.",
    "sources": [
      {
        "path": "Workshop/Display check.md",
        "heading": "Measurement",
        "excerpt": "In daylight, text on the second screen looked washed out."
      }
    ]
  }
]
```
````

Select **Checking a screen in daylight** and look under **Linked Obsidian notes** for **Display check**. Select the square, then **Open source passage** to jump to **Measurement**. If the excerpt changes, the plugin stops displaying it as evidence. When only some cited passages can be verified, you can still open them and the model reading is withheld.

To attach the passage to an experience already captured by the CLI, add an `episode` property whose value matches that record’s `episode.id`. Existing vaults can keep their original folder names, registry names and ring labels.
