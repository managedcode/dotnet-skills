# External Sources

This directory isolates vendir-managed upstream repositories from the human-maintained `catalog/` tree.

## Layout

- `vendir.yml`: transport-only fetch config for vendir
- `vendir.lock.yml`: pinned upstream SHAs
- `upstreams/`: checked-in vendored snapshots
- `imports/*.json`: local normalization policy and overrides for the importer

## Rules

- Keep vendir transport details here instead of mixing them into `catalog/`.
- Keep `imports/*.json` overrides-only. Do not mirror every upstream plugin there.
- Let `scripts/import_external_catalog_sources.py` discover plugins from vendored `plugin.json` files. Plugins that omit `skills` use `skills/*/SKILL.md`. An explicit list takes precedence, including an empty list.
- Standalone discovery covers `.agents/skills/*/SKILL.md` and `.github/skills/*/SKILL.md`. Repositories without plugins can also supply `skills/*/SKILL.md` or a root `SKILL.md`. The latter includes `references/`, `scripts/` and `assets/` by default. Use `rootSkillExtras` to include additional top-level runtime files or directories and limit their contents in `vendir.yml`.
- Every `imports/*.json` file must have a `credits` block for the original author. The importer rejects a config without it, copies the block into each package `manifest.json`, and the public site shows it on every skill card and page. Take the values from the upstream repository, not from the catalog. Add the same source to the "Imported skills" table in the root `README.md`.

  ```json
  "credits": {
    "author": "Egor Bogatov",
    "authorType": "Person",
    "authorUrl": "https://github.com/EgorBo",
    "license": "MIT",
    "licenseUrl": "https://github.com/EgorBo/BlazingFastDotnet/blob/main/LICENSE"
  }
  ```

  `authorType` is `Person` or `Organization`.
- Enable `fingerprintSkills` when upstream can change files between releases. Each installed skill gets its upstream version plus a fingerprint of its own payload. A change to a Cinetic Studio script therefore updates Studio independently of the Remotion kit.
- Game Mechanics uses `referenceOnly` because its source lists no redistribution license. Vendir fetches the original into a Git-ignored directory for validation. The importer takes the local guide under `imports/game-mechanics-skill/`, fills in the pinned URL and SHA-256, then fingerprints the installed guide. Keep the upstream text out of commits and distribution archives.
- Cinetic ships a reviewed npm lock in `imports/cinetic/package-lock.json`. Vendir keeps upstream’s manifest and excludes its lock. The importer applies the reviewed versions and npm overrides before fingerprinting. When dependencies change, review the new manifest, update `npmLock` and the lock together, then verify the imported kit with `npm ci --ignore-scripts` and `npm audit`. Remove this override once the upstream kit includes the fixes.
- Put local policy here only when upstream does not know it: catalog type, category, package naming, compatibility, or skill-level package trigger overrides. Use `standaloneVersion` for the base guidance version when upstream has no authoritative version metadata; imports append a deterministic source-content fingerprint so nightly changes become detectable installed-skill updates; use `standaloneVersionFile` when upstream supplies it. Set `licenseFile` when the upstream license sits outside the skill tree so catalog distributions carry that original license too.

## Flow

```mermaid
flowchart LR
  A["vendir.yml"] --> B["upstreams/<repo>/"]
  B --> C["plugin or canonical skill auto-discovery"]
  D["imports/*.json overrides"] --> E["scripts/import_external_catalog_sources.py"]
  C --> E
  E --> F["catalog/<type>/<package>/"]
  B --> G["Reference only · verify name and hash"]
  D --> G
  G --> H["Local guide with pinned upstream link"]
  H --> F
```

## Local Refresh

```bash
bash scripts/sync_external_catalog_sources.sh
```
