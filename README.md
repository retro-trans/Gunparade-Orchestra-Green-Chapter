# Gunparade Orchestra Green Chapter

![Gunparade Orchestra Green Chapter](docs/social-preview.jpg)

An English fan translation of *Gunparade Orchestra: Midori no Shou – Ookami to Kare no Shounen* for PlayStation 2.

## Contribute

Help proofread dialogue and test routes. Share a screenshot, the in-game date, character, steps to reproduce and patch version on [Discord](https://discord.gg/nZBZfTDfCP) or [open an issue](https://github.com/retro-trans/Gunparade-Orchestra-Green-Chapter/issues). Please leave game files out of reports.

## Play it

[Download English v0.8.0](https://github.com/retro-trans/Gunparade-Orchestra-Green-Chapter/releases/tag/v0.8.0) for the Japanese PS2 disc. It includes dialogue, briefings, menus, help, item descriptions, battle reports and selected graphics.

### Apply

Use [Retro Trans](https://github.com/retro-trans/retro-trans-tools/releases/latest). Refresh the catalog, open **Automatic**, select your clean Japanese ISO, choose **Latest** and save to a new ISO. Start the game from a fresh boot. Old emulator states can keep Japanese text in memory. Memory card save compatibility is unverified. Back up your saves first.

For manual installation, download the patch below and use xdelta3.

| Platform | Edition or DLC | Required input | Patch |
| --- | --- | --- | --- |
| PS2 | Japan · SCPS-15108 | Original unmodified ISO | [GPO-Green-v0.8.0.xdelta](https://github.com/retro-trans/Gunparade-Orchestra-Green-Chapter/releases/download/v0.8.0/GPO-Green-v0.8.0.xdelta) |

```sh
xdelta3 -d -s original.iso GPO-Green-v0.8.0.xdelta Green-English.iso
```

Both images are 2,532,507,648 bytes. Compare SHA-256 hashes with the following values. The release also includes SHA256SUMS.txt for the patch and BUILD-MANIFEST.json for the build.

| ISO | SHA-256 |
| --- | --- |
| Japanese | `88195df13f228b1f451d1ea9862a6d13116ab6cbbd0111c98a90a35b253ae6be` |
| English | `e97170336b51182ebb83b74a860ab7016296a93378be6f911bcfa6f5399623e6` |

## Check the translation

![Battle Stats showing the class and rank columns](work/ui/20261223_200820_352129_qa0_rank8.png)

Compare your Battle Stats screen with this capture after the first victory. Check the spacing before Rank, especially on Aslt and Arty. rows. For dialogue corrections, include the line and the choice that led to it.

## Translate it

Follow the [editing guide](docs/editing.md). Put a clean ISO in the project root. Extract it, edit the English values in a scene batch, then validate and rebuild.

```sh
python tools/disc.py --write
python tools/strip_jp.py
python tools/build.py --write
python tools/build.py --verify
```

## What is here

| Path | Purpose |
| --- | --- |
| [tools](tools) | Disc, script, font, interface and test utilities |
| [English text](work/translation/en) | English entries and image differences |
| [Glossary](work/glossary) | Recurring names and terms |
| [UI](work/ui) | Screen measurements, strings and test records |

## Using these tools

Install Python 3 and run the following from the project root. Run the UI tests after building the English ISO.

```sh
python -m pip install -r tools/requirements.txt
python -m unittest discover -s tools -p test_ui_port.py
```

## Do not sell this

This fan patch is free. Supply your own copy of the game. Do not sell the patch or distribute patched game images.

## Credits

**pow** leads the project. AI assisted with translation, editing and tooling. Our review process checks accuracy first, then clarity and character voice, then spelling and punctuation. The project draws on White Chapter’s font and interface work. Thanks to the PCSX2, xdelta3 and Retro Trans teams.

## Status

English entries cover all 121,688 indexed scenario rows including alternate branches and spacers. Other tables cover 436 item names and 489 commands. Human proofreading coverage has not been measured.

The opening and school menus were tested from New Game in PCSX2. A PINE playtest from a pre-battle checkpoint reached Major Victory at Miyoshi Waterfall and continued through the records and War Update to End of Day. The v0.8.0 results check used a copied checkpoint with refreshed disc data and cached class labels. The full campaign, every branch and real PS2 hardware remain untested. Some images and dynamically generated labels may still appear in Japanese.

See the [changelog](docs/releases.md).

