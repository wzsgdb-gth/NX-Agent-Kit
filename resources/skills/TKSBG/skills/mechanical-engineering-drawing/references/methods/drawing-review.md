# Review line and text collisions

## Run the local check

Identify the sheet revision and keep the input intact. Use a fresh output folder per sheet.

```sh
python scripts/draw.py inspect path.pdf --out review
```

Reports are written in Chinese. If the command is unavailable, report
the missing dependency. Label any visual-only inspection separately.

Read the process status and warnings before interpreting the findings.

| Exit | Interpretation | What to do |
| --- | --- | --- |
| 0 | No candidates or warnings | State the scope of the check. |
| 1 | Candidates found | Review each location in context. |
| 2 | Input or invocation error | Read diagnostics. Discard any stale reports. |
| 3 | Manual review required, even if candidates exist | Record affected pages and limitations as well as any findings. |

## Verify in context

- Pair each candidate in the JSON with the same page and region in the HTML and original PDF. Check the entire annotation at readable zoom, including leader, arrows, symbols and adjacent digits.
- Use the default paper coordinates in millimetres from the lower left. The default rendering resolution is 480 dpi. Paper distances locate marks on a sheet. Read part dimensions from the callouts.
- Distinguish a line through a glyph from an intentional underline, frame, or adjacent stroke. Record the affected text, page, location, and a verdict of **obscured**, **intentional or clear**, or **uncertain** with the visual reason.
- Keep uninspectable regions open. A scan or outlined lettering can look like ordinary text to a reader while lacking usable PDF text. Zero candidates cannot establish complete dimensioning, tolerance correctness or compliance.

For a revision check, run both PDFs separately. Match by view, feature and
callout because the layout can move. Verify that the original text still
exists and remains legible. List resolved, new and unresolved issues, including
changes in coverage. A deleted callout can also make a finding disappear.

Return the reports with a short table of verified observations and remaining
manual checks. Keep any proposed edits separate from the observations.
