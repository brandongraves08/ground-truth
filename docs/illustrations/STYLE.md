# Ground Truth node illustrations - style

House style for every node-kind illustration in this repo. Follow it exactly so the set reads as one family.

## Canvas and frame
- Root: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" width="640" height="360" role="img" aria-labelledby="t d">` with `<title id="t">` and `<desc id="d">`.
- Card: full-bleed rect, `rx="16"`, fill `#12161B`, stroke `#2A3138`, stroke-width `1`.
- Safe margin: 28px. Nothing important closer than that to the edge.
- No external references, no raster images, no embedded fonts, no filters, no gradients.

## Layout
- Standard cards use a 640x360 canvas. Wide cards use 960x480: `mesh-overview.svg` and the protocol flows in `flows/` (same card frame and palette, a title strip top-left, and a caption at the bottom instead of the text column).
- Illustration zone: x 32..368. Device drawing centered near (196, 168), max 300 wide, max 210 tall.
- Text column: left edge x=392, right edge 608.
  - Kind tag: uppercase, 11px, weight 600, letter-spacing 2, fill `#E0A458`, baseline y=96.
  - Title: 20px, weight 600, fill `#F2EFE8`, baseline y=124.
  - Caption: 13px, weight 400, fill `#9AA3AB`, line height 19, hand-wrapped to at most 34 characters per line, first baseline y=152.
- Mesh mark: bottom-right near (598, 320). Three 3.5px dots in `#8FA3B8` at opacity 0.55, connected by 1px lines, triangle arrangement. Identical on every card.

## Device drawing
- Flat front view, geometric, rounded corners. Outline stroke `#0B0E11`, stroke-width 3, stroke-linejoin round. Body fill `#E9E5DC`.
- Screens/panels: fill `#1B2229`.
- Accent glyphs only: amber `#E0A458` = power/radio/signal; sage `#7FB3A6` = storage/library; blue-grey `#8FA3B8` = network. No text labels inside the device screen.
- One soft ground ellipse `#000` at opacity 0.18 under the device. No other shadows.
- Keep detail legible at 320px wide: few shapes, no hairlines below 1.5px.

## Typography
`font-family="Inter, 'Segoe UI', Helvetica, Arial, sans-serif"`.

## Validation
- XML parses (`python3 -c "import xml.etree.ElementTree as ET; ET.parse('FILE')"` if `xmllint` is absent; stdlib parsing is fine here because the files are local and ours).
- `rsvg-convert -o /tmp/check.png FILE` exits 0.
- File size under 20 KB.
- Look at the rendered PNG before committing: legibility, hierarchy, clipping, and family consistency are visual checks, not test checks.
