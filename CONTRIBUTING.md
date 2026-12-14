# Contributing to clipburn

Thanks for helping! clipburn is small on purpose: one CLI, ffmpeg does the
heavy lifting, Whisper stays an optional extra.

## Dev setup

```bash
git clone https://github.com/hapiarp/clipburn
cd clipburn
pip install -e ".[whisper,dev]"
pytest
```

You also need `ffmpeg`/`ffprobe` on your PATH.

## Guidelines

- Keep the base install dependency-free; new heavy deps go behind extras.
- Add a test for every behaviour change (tests must not need Whisper models
  or network access).
- Caption style changes should include a rendered frame in the PR so the
  safe-zone placement can be reviewed visually.
- One feature per PR; update CHANGELOG.md under "Unreleased".

## Reporting bugs

Use the bug report template and include your ffmpeg version
(`ffmpeg -version | head -1`), the exact command, and the full error output.
