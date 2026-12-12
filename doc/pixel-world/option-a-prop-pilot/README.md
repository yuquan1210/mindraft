# Option A prop pilot source art

These Mindraft sprites were generated with OpenAI ImageGen using the approved Option A furniture scale image as the style reference. The footstool and timer each received one ImageGen revision after art review. The footstool was then reduced to the owner's approved size by re-exporting its selected source. The runtime exports and the source PNGs in this directory are dedicated under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

| Asset ID | Logical bounds | 4× PNG | Placement | Interaction | Source |
| --- | --- | --- | --- | --- | --- |
| `reading-footstool` | 15 × 11 | 60 × 44 | Floor with a 2 × 1 tile footprint | `read` | [Revision 2](source/reading-footstool-v2.png) |
| `desk-timer` | 8 × 7 | 32 × 28 | Tabletop mount | `write` | [Revision 2](source/desk-timer-v2.png) |
| `wall-map` | 12 × 10 | 48 × 40 | Wall mount | `plan` | [Draft 1](source/wall-map-v1.png) |

The export script uses the saved crop rectangles around the visible alpha bounds. It preserves each source's proportions, downsamples with Quartz high interpolation, and aligns the visible sprite to the bottom center of its transparent sRGB canvas. [ImageGen prompts](image-prompts.md) · [Export script](export-sprites.swift)

To reproduce the sprites on macOS, run this from the repository root:

```sh
swift doc/pixel-world/option-a-prop-pilot/export-sprites.swift dashboard/assets
```
