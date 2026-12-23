# Editing English text

Install the [dependencies](../tools/requirements.txt) and use the [build commands](../README.md#translate-it) from the project root. Extract a clean SCPS-15108 ISO with disc.py first. Keep local data in work/source.

Open a scene_batch file in [the English folder](../work/translation/en). Change the value for the relevant member and offset. Preserve IDs, substitutions, line breaks and control codes. Use the [glossary](../work/glossary) for spellings. Compare the line to the source in context, read for natural dialogue and character voice, then proofread the final wording.

Run strip_jp.py to check the exports. Build and verify work/output/midori-0.8.0.iso. Boot the new image and revisit the scene to check line wrapping and choices. Submit only English edits and relevant tools. Leave the extracted Japanese text and game images on your machine.
