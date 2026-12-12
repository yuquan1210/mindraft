# Mindraft Option A room art

The Option A studio, resident, furniture, and habit sprites were generated for Mindraft using OpenAI ImageGen and sized to Mindraft's tile grid. The artwork is published under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

The room is 256 × 192 logical pixels. The character sheet has four 16 × 24 logical frames laid out horizontally. The manifest's `sprite_scale` is 4, so the room PNG is 1024 × 768 and each character frame is 64 × 96. Prop PNGs also use four times their listed dimensions. The renderer uses the logical dimensions for placement and the PNG dimensions for drawing.

Use the resident and the approved furniture as scale references when preparing new props. The logical sprite bounds are 34 × 35 for the writing desk, 19 × 14 for the tea table and set, 22 × 25 for the reading chair, and 26 × 38 for the bookshelf. [See them on the same floor line in the Dashboard renderer](../../doc/screenshots/pixel-world-option-a/furniture-scale.png).

Option A uses manifest compatibility version 2.0.0 and the v1 JSON schema. Floor props include a width and depth in tiles for placement on free floor space. The room manifest defines wall and tabletop mounts in logical pixels. The tabletop mount references its host prop and shares its interaction station.

Additive prop releases can retain the compatibility version. The scene history records newly allocated slots, which lets older scenes acquire new placement types during normal analysis. Changing an existing slot or room layout requires an explicit compatibility plan.

The first prop pilot adds a reading footstool, desk timer, and wall map to the catalog. Their ImageGen source PNGs, prompts, and reproducible 4× export settings use the same CC0 1.0 dedication as the other Option A artwork. [Prop pilot sources and export guide](../../doc/pixel-world/option-a-prop-pilot/README.md)
