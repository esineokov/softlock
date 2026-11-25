# Vendored: @relate/relate-wasm 1.2.0

Relate, the embedded graph database, compiled to WebAssembly. The page loads it from here,
so it needs no network other than its own origin (no CDN, no bundler, no `node_modules`).

| | |
|---|---|
| Package | `@relate/relate-wasm` |
| Version | 1.2.0 |
| Licence | Apache-2.0 (the `license` field of `package.json`: `"license": "Apache-2.0"`) |
| Source | public npm registry |
| Obtained | 2026-11-25 |

Command (run in the git-ignored `.tmp/` folder, then the files below were copied unchanged):

```
npm pack @relate/relate-wasm@1.2.0
tar -xzf relate-relate-wasm-1.2.0.tgz
```

Tarball `relate-relate-wasm-1.2.0.tgz`: 2,579,158 bytes, npm shasum
`409b30b7f6e6c5eb0ed6b70a55c0bf7c772be429`.

| File | Bytes | SHA-256 |
|---|---|---|
| `relate.js` | 26,133 | `982fc4dd339e7b2728e09a16a0028e4b1aaa457013824e4605cf457934968301` |
| `relate_bg.wasm` | 7,184,533 | `ee6e8c6a40c234cb99fd0b85f8acca9318b87649315bc9776eaaac26ab448324` |
| `package.json` | 874 | `27fe345f97108f3b89707f48bb204ff4e5cb98e9ba12fa1724b72465d304f855` |
| `snippets/relate-wasm-dd0c6225f894802b/js/opfs.js` | 3,101 | `493a1c8d8a761ead191addd9701a2dd15276db250cda2323ad3659c1c9c7474e` |

`relate.js` imports the `snippets/…/opfs.js` file (wasm-bindgen glue for OPFS storage) at load
time, so it is vendored too even though the page only uses the in-memory database.

The tarball contains no LICENSE file and no third-party notices; the licence is stated only by
the `license` field of `package.json` and by the "License: Apache-2.0" section of the package's
own README (not vendored). Files of the package that are not vendored: `README.md`, `relate.d.ts`,
`relate_bg.wasm.d.ts`, `opfs.js`, `opfs.d.ts`, `trap.js`, `trap.d.ts`.

## Licence files (not from the tarball)

`LICENSE` and `THIRDPARTY-NOTICES.md` in this folder are not part of the npm tarball. They were
downloaded unchanged on 2026-11-25 from the source repository named by the `repository` field of
`package.json` (`https://github.com/relatedb/relate`), at its tag `v1.2.0` (commit
`e0ea5364737f4b005190d13f59802eac311422bb`):

| File | Source URL | Bytes | SHA-256 |
|---|---|---|---|
| `LICENSE` | `https://raw.githubusercontent.com/relatedb/relate/v1.2.0/LICENSE` | 11,348 | `ac87d12e27d69f09130a7b4178e48e995ab131e4b476aa188e58ffac7ed7fab3` |
| `THIRDPARTY-NOTICES.md` | `https://raw.githubusercontent.com/relatedb/relate/v1.2.0/THIRDPARTY-NOTICES.md` | 49,777 | `d81c94a78eeb4b2bba3052cb3740bdd2f234b377f8063ad4ae59816af1718172` |

`LICENSE` is the Apache License 2.0 with the line "Copyright 2026 The Relate Authors".
`THIRDPARTY-NOTICES.md` says it lists the third-party Rust crates included in Relate's binary
releases, the WASM bundle among them, with their licence texts.
