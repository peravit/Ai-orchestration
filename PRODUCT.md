# Workflow Runner
## Platform
Local Windows app served by Streamlit on loopback. Thai interface with English workflow names and filenames.
## Users and purpose
A person commissioning multi-step GPT and Claude work needs to check progress, approve analysis, investigate interruptions and compare proposal revisions before using the files.
## Constraints
Preserve local storage, workflow editing, task handoffs, folder shortcuts and downloads. Separate local simulations from subscription work. Starting or resuming subscription work requires explicit confirmation. SCI runs include two mandatory edits and three reviews. Older runs and general workflows can lack review scores.
## Product principles
Prefer actual step counts and review data. Keep active and waiting work easy to find. Pair colors with text. Keep controls usable at narrow widths and render Thai labels without clipping.
