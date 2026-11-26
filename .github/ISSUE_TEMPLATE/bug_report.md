---
name: Bug Report
about: Report a bug or reproducible issue with Sibox
title: "[Bug]: "
labels: bug
---

## Summary
A concise description of what happened vs. what you expected.

## Environment
- **OS**: macOS version (e.g. macOS 15.3 Apple Silicon)
- **Sibox Version**: output of `sibox version`
- **Provider**: Google Colab / AutoDL / SSH Node
- **Profile**: e.g. `comfyui`, `llm-serve`, `robotics-sim`

## Diagnostics Bundle
Please export **Logs & Doctor -> Export Redacted Diagnostics (.zip)** (`GET /api/diagnostics/bundle`) and attach it if relevant. Sibox automatically strips Keychain tokens, passwords, and local `$HOME` usernames from the archive.

## Steps to Reproduce
1. ...
2. ...
