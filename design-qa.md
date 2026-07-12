# Night Archive Design QA

- Source visual truth: selected `Night Archive` Product Design concept.
- Evidence: desktop, focused-composer, comparison, and mobile screenshots were inspected locally and are not committed.
- Desktop viewport: `1490 x 1057`
- Mobile evidence viewport: `390 x 844`

**Desktop Result**
- Layout matches the selected three-zone composition: compact dark navigation rail, warm reflection canvas, and dark context panel.
- Oversized editorial headings and the former tinted empty-state block were reduced to a calmer working hierarchy.
- The composer is visually subordinate to the reflection, remains anchored at the bottom, and no longer overlaps the prompt actions.
- Material Symbols supply all visible icons; no placeholder or handcrafted SVG assets are used.

**Composer Verification**
- Focused background: transparent.
- Focused box shadow on the textarea: none; the focus treatment stays on the composer boundary.
- Three-line input: `92px` client height and `92px` scroll height, so every line is visible.
- Ten-line input: height capped at `112px`, scroll height `266px`, and `overflow-y: auto` activates only after the cap.
- The composer grows from about `94px` to `147px` without covering its disclaimer.

**Mobile Finding And Fix**
- The first `390 x 844` capture exposed a legacy `max-width: 980px` column rule and a composer clipped behind the bottom navigation.
- The mobile header now explicitly returns to a horizontal layout.
- The composer is absolutely anchored above the bottom navigation and the chat reserves `10rem` for its maximum expanded height, preventing message or navigation overlap.
- A post-fix mobile screenshot could not be captured because the active in-app browser session stopped further localhost inspection. The CSS correction and non-browser checks are complete, but this remains a visual verification gap.

**Residual Risk**
- [P2] Re-capture the final mobile state at `390 x 844` when localhost browser inspection is available, then verify the context drawer and expanded ten-line composer together.

final result: desktop passed; mobile post-fix capture pending
