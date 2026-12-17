---
name: "Workflow Runner"
description: "A Thai workflow dashboard with a peach progress dial and three review scores."
colors:
  ink: "#211e19"
  muted: "#6a645a"
  orange: "#ffa16a"
  rust: "#a03e14"
  paper: "#f5f2ec"
  line: "#eae6dd"
  olive: "#4c671f"
  surface: "#ffffff"
  dial-rest: "#e6e1d7"
  final-bar: "#829951"
  success-fill: "#e4edcf"
  running-fill: "#ffdfc5"
  error-fill: "#ffe1d8"
  error-text: "#9e351d"
  widget-accent: "#ac451b"
  widget-border: "#dad6cd"
typography:
  display:
    fontFamily: "Segoe UI, Leelawadee UI, Tahoma, sans-serif"
    fontSize: "13.5cqw"
    fontWeight: 600
    lineHeight: 1.24
    letterSpacing: "-0.04em"
  headline:
    fontFamily: "Segoe UI, Leelawadee UI, Tahoma, sans-serif"
    fontSize: "1.55rem"
    fontWeight: 600
    lineHeight: 1.5
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Segoe UI, Leelawadee UI, Tahoma, sans-serif"
    fontSize: "1.17rem"
    fontWeight: 600
    lineHeight: 1.5
  body:
    fontFamily: "Segoe UI, Leelawadee UI, Tahoma, sans-serif"
    fontSize: "1rem"
    lineHeight: 1.5
  label:
    fontFamily: "Segoe UI, Leelawadee UI, Tahoma, sans-serif"
    fontSize: "0.91rem"
    lineHeight: 1.5
rounded:
  track: "8px"
  button: "14px"
  row: "16px"
  panel: "24px"
  status: "40px"
  nav: "100px"
  widget: "0.8rem"
spacing:
  rows: "4px"
  label: "10px"
  columns: "12px"
  stack: "16px"
  compact: "20px"
  overview: "36px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.surface}"
    rounded: "{rounded.button}"
    padding: "0.5rem 0.95rem"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.button}"
    padding: "0.5rem 0.95rem"
  nav-new:
    backgroundColor: "{colors.orange}"
    textColor: "{colors.ink}"
    rounded: "{rounded.nav}"
  input:
    backgroundColor: "{colors.line}"
    textColor: "{colors.ink}"
    rounded: "{rounded.widget}"
  status-success:
    backgroundColor: "{colors.success-fill}"
    textColor: "{colors.olive}"
    rounded: "{rounded.status}"
    padding: "6px 13px"
  meter:
    width: "min(100%, 338px)"
    typography: "{typography.display}"
    textColor: "{colors.ink}"
  scoreboard:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.panel}"
    padding: "21px 27px 17px"
  step:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.row}"
    padding: "14px 18px"
---
# Design System: Workflow Runner

## Overview

**Creative North Star: "The progress dial"**

The peach arc shows how far a run has advanced. The adjacent white panel shows how the document changed across reviews. Read the percentage and scores independently.

Keep Thai labels close to each value. A quiet ivory background separates the overview from the expandable steps below.

**Key Characteristics**

- Segmented progress arc with a completed step count
- Three aligned review scores with signed changes
- Text and icons for workflow states

## Colors

### Primary

Peach marks completed segments, the first two score bars and the new job action. Rust identifies the count beneath the percentage and outlines keyboard focus. Streamlit uses its own darker widget accent.

### Secondary

Olive marks success and gains. The lighter green bar identifies the final version regardless of score. Use pale peach for active work and approval, pale red for failures, interruptions and losses, and warm grey for queued or cancelled work.

### Neutral

Set ink on ivory paper. Use white for grouped results and expandable rows, muted text for metadata, and thin dividers between navigation, content and notes.

## Typography

Use Segoe UI with Leelawadee UI and Tahoma fallbacks. Preserve Thai vowel marks with a 1.5 line height. Use tabular numbers.

### Hierarchy

The percentage scales with the arc width. The run headline and score numbers share a desktop size. Panel titles sit one step above body text. Keep dates, mode and notes smaller.

## Layout

Center the page within 1080px with 2.5rem side padding. Give the meter 39% of the overview and a 36px gap before the review panel. At 900px and below use 36%, a 20px gap and 17px panel padding.

At 740px and below use 1rem gutters. Keep the brand and new job action together, then wrap navigation. Place status below the 1.16rem heading. Stack the 274px maximum dial above scores with a 16px gap. Move step details onto a second line.

## Elevation & Depth

Use flat fills without shadows. Keep the dial directly on paper and use white panels for comparisons and details.

## Shapes

Use rounded sectors and clip score fills to their tracks. Reserve pills for navigation and status. Give the score panel the widest corners among rectangular surfaces.

## Components

- **Navigation and actions.** Use ink for the selected page and primary buttons, white for file actions. Buttons have a 43px minimum height. Hover warms the fill. Disabled actions use a muted fill at 55% opacity.
- **Inputs.** Keep native Streamlit widget borders and a rust caret. Keyboard focus uses a 3px rust outline with a 2px offset.
- **Run status.** Pair the dot with Thai status text. Show the running step in a tinted strip below the overview.
- **Meter.** Fill the 192° arc by the proportion of successful tasks and quality stages. Short runs subdivide sectors. Center the bolt, percentage and count above the elapsed time strip.
- **Review panel.** Align each version, 12px bar, score out of 100 and change. Show pending status until scored. Without review stages, show up to four recent task durations on 9px tracks.
- **Step list.** Pair each numbered summary with a state icon, text and available duration. Expand for files and logs. Use a warm hover fill and rust text.

Disable button and bar transitions when reduced motion is requested.

## Do's and Don'ts

### Do:

- **Do** label simulation scores and distinguish them from Claude reviews.
- **Do** let long Thai titles wrap and keep filenames readable.

### Don't:

- **Don't** show a missing score as zero.
- **Don't** infer a passing grade from the green final bar.
