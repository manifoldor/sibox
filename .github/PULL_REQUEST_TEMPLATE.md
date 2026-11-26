## Summary
Describe what this PR changes and why.

## Checklist
- [ ] Preserves zero external CDNs and bilingual ZH/EN copy parity
- [ ] Passes `py_compile`, `bash -n`, ES module syntax checks (`node --input-type=module --check`), `swiftc -typecheck`, and `python -m unittest discover -s tests -v`
- [ ] Zero hardcoded local usernames, SSH hostnames, secrets, or real cloud credentials
- [ ] Does not allocate real cloud GPUs or mutate real SSH hosts during automated tests
