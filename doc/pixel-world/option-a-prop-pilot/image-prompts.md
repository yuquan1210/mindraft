# Option A ImageGen prompts

The first drafts used the built-in ImageGen tool with `transparent_background: true` and the approved Option A furniture scale graphic as the sole visual reference. The revisions used the corresponding first draft as the edit target, with true alpha enabled again. The owner reviewed the sprites in the Dashboard and chose a 15 × 11 logical-pixel export for the footstool. The prompt below records the original draft dimensions. [Furniture scale reference](../../screenshots/pixel-world-option-a/furniture-scale.png)

## Reading footstool

### Generation

```text
Use case: stylized-concept. Create one standalone transparent pixel-art game sprite for Mindraft's Option A room: a low rectangular reading footstool. Input image 1 is only the style and camera reference; the new output contains this new footstool alone. Match the foreground furniture in the reference: elevated orthographic front-facing view with a visible top, square horizontal front edges, thin dark brown stepped contours, warm restrained shading, deliberate pixel clusters. A subtly rounded padded sage-gray cushion with a single edge seam on a low walnut frame and very short squared feet. The top is wider than it is deep, the visible silhouette is in a roughly 4:3 width-to-height ratio, the feet are clear at the bottom and imply a common floor contact. Companion piece to the blue reading chair, much lower than the chair's back, locally readable at 24 by 18 logical pixels and 96 by 72 actual export pixels. One object centered with transparent margin. True alpha transparent canvas throughout; no other furniture, floor, setting, drop shadow, props, text, logos, UI, watermark, checker squares, smooth gradients, or split panels. Keep the silhouette very clean, especially at the four feet and top corners.
```

### Revision used for export

```text
Use case: precise-object-edit. Input image 1 is the transparent Mindraft reading-footstool sprite to edit. Keep this exact low, wide, sage-grey upholstered footstool, walnut frame, centered silhouette, warm-brown stepped pixel outline and straight-on elevated orthographic camera. Make a focused art-direction revision for legibility at 24×18 logical px. Separate the upholstery top and front with one simple, slightly lighter seam across the front edge and a deeper sage tone on the front plane. Make the two visible front walnut feet slightly thicker and more distinct below the frame, with high-contrast stepped outlines and a flat shared floor line. If rear feet are visible in this camera, make them small tucked-back details, never compete with the front feet. Keep this low and wide, with very short feet. Preserve the object framing and true alpha transparent canvas. No floor, ground shadow, other objects, text, logos, smooth gradients or checkerboard. This is a refinement of the attached sprite.
```

## Desk timer

### Generation

```text
Use case: stylized-concept. Create one standalone transparent pixel-art tabletop game sprite for Mindraft Option A: a small warm-ivory mechanical desk timer with one charcoal circular dial and a clearly legible rose-brown pointer. Input image 1 is only style and camera reference; the new output contains this single new timer. Match the warm ivory and dark warm-brown stepped pixel contours of the teacup and desk in the reference. Use the same straight-on elevated orthographic view as the desk, showing a small top with one low cylindrical winding knob and a straight flat resting base. A simple cream case, an oversized dark clockwork dial with warm brown bezel, one pointer in dusty coral, two or three discrete shading steps. Silhouette width-to-height about 8:7; aimed at tiny 8 by 7 logical pixels and 32 by 28 output pixels, so the pointer and dark dial must remain obvious. Single standalone item centered with transparent margin. True alpha transparent canvas, no shadow outside its base, no underlying floor or desktop, no numbers, ticks, letters, badges, extra objects, checkerboard, soft glow, or watermark.
```

### Revision used for export

```text
Use case: precise-object-edit. Input image 1 is the transparent Mindraft desk-timer sprite to edit. Preserve its warm ivory case, charcoal dial, warm walnut bezel, muted coral pointer, flat base, slight overhead view, stepped warm-brown pixel outlines and surrounding true alpha transparency. Make two localized readability adjustments for an 8×7 logical px tabletop sprite: shorten the coral pointer to roughly half the distance from the center hub to the dial rim and widen it into a solid bold stepped pointer. Reduce the tall winding knob to a small low rounded nub that still clearly protrudes. Keep the dark dial, surrounding cream case and single subtle highlight. No ticks, digits, lettering, extra hands, additional accessories, table surface, ground shadow, checkerboard or watermark. Return the same single timer as an isolated alpha-transparent sprite.
```

## Wall map

### Generation used for export

```text
Use case: stylized-concept. Create one standalone transparent pixel-art wall prop game sprite for Mindraft Option A: a tiny walnut-framed map. Input image 1 is only style and palette reference; the new output contains this new frame alone. Match the room reference's restrained colors, warm brown stepped outline, and readable miniature pixel clusters. Face-on rectangular wall frame, about 6:5 width-to-height, slightly wide, with straight even corners. Thin warm walnut edges, golden oat-colored paper with just two or three bold simplified irregular geographic shapes in muted sage and slate blue, no labels or decorative lines. It should read as a map, with softly jagged coastlines, at 12 by 10 logical pixels and 48 by 40 actual export pixels. Restrained flat palette and one small top bevel highlight. One main frame, centered with alpha-transparent margin; true alpha canvas, no wall or external shadow, no extra objects, no compass rose, no letters, numbers, grid, watermark, UI, or checkerboard.
```
