# SoftLock

Checks game levels for softlocks using the Relate embedded graph database.

## Readable diff for committed stores

`stores/**/graph.json` is a single line, so a plain `git diff` is unreadable. Enable a readable diff locally:

```
git config diff.json.textconv "python -m json.tool"
```
