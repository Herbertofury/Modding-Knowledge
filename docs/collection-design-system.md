# Collection workbench — visual and interaction standards

**Design intent.** A compact, source-grounded research workspace, not a landing page. Inspired by the bold tinted monochrome, condensed numerical hierarchy, technical texture, live inline demonstrations and clickable data visuals on [Blood](https://blood-lang.org/) and the independent [Built with Blood](https://buildwithblood.com/) directory (observed 2026-12-29). Borrow the interaction principles, not their logos, assets, copied CSS or unnecessary vertical spacing. The latter is also a research lead list, not independent performance verification.

## A shared desktop-first system

- Dark ink, restrained technical texture, square-ish geometry, readable typography with monospace for metadata and numbers, and truthful signal colors. Native system fonts; no remote resources, tracking, heavy blur or default background render loop.
- Themed accent tokens per collection: Minecraft green, Skyrim frost blue, Sims 4 lime, Sims 3 cyan, Cyberpunk yellow, Fallout 4 amber, Oblivion warm coral. Light theme gets its own darker readable accent. Theme and density are local-only.
- Compact hero and controls, no opening billboard. All counts are real reviewed records, never described as verified mod counts. All scope/version/source caveats retained.
- A complete table and **optional complete card view** share identical sorted/filtered identities; no virtualized or hidden rows, paging, missing facts, culling or guessed ratings. View switching removes only the inactive redundant presentation; every selected entity remains visible in the active view.
- Clickable facet bands, removable chips, direct column sorts, keyboard shortcuts, local favorites, adjustable density, comparison tray and exact source modal. Compare different metrics only with explicit scope and unknowns.
- **Discovery current** is a small optional-feeling strip: actual names from the current full result set, links to stable record IDs (hash deep links), cyclical groups of six with exact position/count, and a user-triggered drop animation. The wave is a supplemental navigator, never a substitute for the complete table/card list.
- **Collection pulse**: explicitly toggle a compact pointer-reactive canvas of actual record-kind bands. Tap or keyboard-select a band to apply its filter. Native facet buttons provide equivalent keyboard access. The canvas never animates at idle; pointer motion springs settle within 340ms, and reduced-motion uses static rendering. No audio, WebGL, network or external dependency.
- Full evidence dialog, accessible name, focus restoration, keyboard escape, sticky table headers, visible focus and reduced-motion/high-contrast support. Mobile: contained table scrolling or cards; do not horizontally scroll the whole page. Keep original public JSON and SQLite downloads intact.

## Source-informed challenger decisions

| Reference | Decision |
|---|---|
| [Impeccable](https://github.com/pbakaus/impeccable), [Anthropic frontend-design](https://github.com/anthropics/skills/tree/main/skills/frontend-design), [UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | Use as design review and inspiration: critique hierarchy, compact density, accessibility, interaction feedback, real-size visual audit. No unreviewed skill installation or third-party scripts. |
| [Linear filters](https://linear.app/docs/filters), [shadcn data table](https://ui.shadcn.com/docs/components/radix/data-table) | Adopt clear active filters, quick toggles and sorting concepts; keep existing native JS/offline architecture rather than adding framework or virtualization. |
| [USWDS tables](https://designsystem.digital.gov/components/table/), [W3C dialog](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/), [MDN reduces motion](https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Media_queries/Using_for_accessibility) | Keep real semantic tables, labelled native dialogs, focus visibility and user motion preferences. |
| [Rapier JS/WASM](https://rapier.rs/docs/user_guides/javascript/getting_started_js/) | Strong opt-in candidate for real collisions/physics explorables. Not imported into this catalog's critical path: WASM boot and continuous simulation are unjustified for the current one-dimensional pulse. GPUI/Blood native toolkits are separate desktop candidates, not substituted into an offline HTML collection. Future explorables must be opt-in, dispose when closed/offscreen, and win full-task latency/resource tests. |

## Verification

Run existing Python, canonical Rust, standalone VM and real browser gates. Compare exact ordered IDs across all games and sorts with:
`git show ef7405f61b85aa5b24156a1086807f70f1d7431a:site/collection.js > /tmp/collection-before.js`
`node tools/benchmark_collection_views.cjs site-dist /tmp/collection-before.js`
The controlled local Node/V8 run checked 77 ordered selections across seven games; warm selection median Minecraft 1.133→0.093 ms and Oblivion 4.220→0.298 ms. This is search/filter/sort compute, **not** end-to-end DOM latency or Windows timing. Browser CI checks all rows/cards, actual wave record links, pulse keyboard filters, comparison, favorites, both themes, narrow layout, zero page exceptions. Preserve no content/schema changes and original entity/observation counts.

Future upgrades: optional saved views and richer proven dependency/source graphs, compact timeline/benchmark comparisons, source-backed visual media where approved, geometry/physics only in an isolated opt-in interactive layer with a measured idle budget. Never invent a relationship, benchmark, rating or compatibility claim to make a visual more interesting.
