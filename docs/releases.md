# Changelog

## Build tools after v0.8.0

The battle script loader now selects only numbered files. This keeps the battle class name table out of the script list when rebuilding from a fresh checkout. Use the main branch for source builds. The downloadable patch is unchanged.

Repeated data now compresses faster during source builds. Cutscene tests check all 19 English exports and compare local draft files when available. The layout test now accounts for the five intentional battle field moves.

## 0.8.0 · First public English patch

- Includes the scenario, item, menu, graphics, help and variable-width font work through 0.1.45 and the fixes for 17 opening and battle interface findings.
- Replaced two overlapping class labels with Aslt and Arty. on Battle Stats. The game displayed only the final word of Assault Trooper.
- Matched credits and commands by digest to support English-only public translation files. The debug controller override stays out of the release image.

The opening and school menus were tested from New Game in PCSX2. A PINE playtest from a pre-battle checkpoint reached Major Victory at Miyoshi Waterfall and continued through the records and War Update to End of Day. The v0.8.0 results check used a copied checkpoint with refreshed disc data and cached class labels. The full campaign, every branch and real PS2 hardware remain untested. Some images and dynamically generated labels may still appear in Japanese.
