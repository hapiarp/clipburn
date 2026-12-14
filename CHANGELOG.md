# Changelog

## 0.1.0 — 2026-12-14

First release.

- One-command pipeline: transcribe (faster-whisper, word timestamps),
  group into 2–4 word caption lines, cut silences ≥ 0.6s with caption
  re-timing, reframe to 720×1280 (crop or blurred-pad), burn karaoke
  captions above the platform safe zone.
- Burn existing `.srt` files without Whisper (`--captions`).
- Caption styles: `karaoke`, `plain`, `punch`; `--uppercase` flag.
- `--srt-only` transcript export, `--keep-ass` for manual tweaking.
- Campaign brief-checker for Indonesian paid clippers: `clipburn check`
  validates duration, 9:16 aspect, required/forbidden hashtags,
  required/forbidden words (caption + transcript), forbidden mentions
  and caption length against a brief JSON or built-in example preset
  (`bevan-mobee`, `miranda`, `drama-pintu-sebelah`); PASS/FAIL report
  per rule, `--json` output, exit code 0/1/2 for pre-posting gates.
- Headline band: `--headline "TEXT"` burns a big bold hook headline in
  a black band across the bottom of the frame (max 3 lines, font size
  auto-shrinks to fit), captions stay above the band.
