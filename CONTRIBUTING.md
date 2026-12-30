# Contributing

This repository is a shared `.NET` skill catalog.

If you maintain a library, framework integration, or developer tool, please add it here so other agents and contributors can understand how and why to use it.

The goal is not to dump links.

The goal is to make usage of a library or project explicit, concrete, and reusable.

## What We Want Contributors To Add

Please contribute:

- New repo-authored skills with clean canonical ids for important libraries, frameworks, and integrations, or new vendir-managed upstream source mappings when official repositories should be imported instead.
- New orchestration agents in `agents/` for broad routing roles, or in `catalog/<type>/<package>/agents/` for package-owned specialist behavior.
- Improvements to existing skills when usage guidance is incomplete or outdated.
- Upstream watch entries for projects that should trigger refresh issues when a new release or documentation change happens.
- Documentation improvements when a skill description, version, category, or compatibility statement is unclear.

## For Library and Project Authors

If you want people to use your library well, please add:

1. Your project to the right upstream watch shard under [`.github/upstream-watch*.json`](.github/)
2. A dedicated skill under `catalog/<type>/<package>/skills/` when the project is important enough to justify one
3. Clear guidance in that skill about:
   - what the library is
   - why someone should use it
   - when it should be preferred
   - how it is typically wired into a real `.NET` project
   - what problem it solves
   - what it should not be used for

The skill must be understandable by someone who has never used your project before.

For upstream watch configuration, keep one obvious config surface:

- [`.github/upstream-watch.json`](.github/upstream-watch.json) for base watch definitions
- [`.github/upstream-watch*.json`](.github/) for shard files

Each shard keeps the same two obvious lists:

- `github_releases`
- `documentation`

Normal entry shape:

```json
{
  "source": "https://github.com/managedcode/Storage",
  "skills": [
    "managedcode-storage"
  ]
}
```

That is enough for automation.
`scripts/upstream_watch.py` derives the watch kind, source coordinates, display name, and default notes at runtime.
Only add extra fields such as `match_tag_regex` or `id` when you actually need them.

## Required Skill Metadata

Every `SKILL.md` must include these frontmatter fields:

- `name`
- `description`
- `compatibility`

Every skill must also include a sibling `manifest.json` next to `SKILL.md` with:

- `version`
- `category`
- optional `packages`
- optional `package_prefix`

Rules:

- `version` is required, lives in the sibling skill manifest, and is shown in the README catalog.
- `description` must be a clear, exact statement of what the skill is and when it should be used.
- `description` is copied into the README catalog, so write it carefully.
- `category` is required and lives in the sibling skill manifest.
- category and catalog type lists are discovered from the scanned catalog and generated into build artifacts; do not add matching root constants in Python or C# when introducing a new category or top-level catalog type.

## Skill Versioning Policy

Use semantic versioning for skill metadata:

- `1.0.0` for a new stable skill
- patch version for clarifications, examples, wording fixes, or small non-breaking improvements
- minor version for meaningful scope expansion or materially better guidance
- major version for a renamed, repurposed, or incompatibly restructured skill

If you materially change what a skill tells an agent to do, bump the version.

## Skill Content Expectations

A good skill is unambiguous.

It should make these points obvious:

- What is this project or library?
- Why would someone use it?
- In which type of `.NET` project does it belong?
- What are the main integration decisions?
- What validations should happen after using it?

If the skill explains non-trivial wiring, runtime flow, integration steps, or decision branches, add at least one Mermaid diagram that makes those details explicit.
Do not leave complex implementation guidance as prose only when a simple diagram would clarify it.

Do not write vague descriptions like:

- "Helper library for communication"
- "Useful storage abstraction"
- "Integration for graphs"

Write precise descriptions like:

- "Provide a provider-agnostic blob storage abstraction for .NET applications that need to work across multiple cloud object storage backends."
- "Use this library when a .NET application wants explicit result objects instead of exception-driven control flow, especially in ASP.NET Core APIs."

## Required Files For A New Skill

Create:

```text
catalog/<type>/<package>/
├── manifest.json
└── skills/
    └── <skill-slug>/
        ├── SKILL.md
        ├── manifest.json
        ├── scripts/       # optional
        ├── references/    # optional
        └── assets/        # optional
```

`SKILL.md` plus its sibling `manifest.json` are the required skill files. For repo-authored skills, `SKILL.md` uses the universal Agent Skills format with YAML frontmatter (`name`, `description`, `compatibility`) that works across Claude, Copilot, Gemini, and Codex. Imported upstream skills keep their upstream markdown verbatim; any local-only metadata such as `compatibility` stays in the sibling `manifest.json`.

Treat `SKILL.md` as the control plane, not the full documentation dump:

- keep trigger conditions, workflow, deliverables, validation, and concise decision logic in `SKILL.md`
- move long official documentation mirrors, API maps, examples, recipes, and deep topic notes into `references/`
- prefer several small topic-focused reference files over one giant omnibus file so agents can load only the material they need
- every meaningful file under `references/` must be referenced from `SKILL.md` or from an index that `SKILL.md` points to directly
- when `SKILL.md` points at `references/`, concise explicit path mentions such as `references/patterns.md` are fine; use Markdown links only when clickability actually helps

## Required Files For A New Agent

Agent placement depends on scope:

- broad orchestration agents live in `agents/<agent-slug>/AGENT.md`
- package-owned specialist agents live in `catalog/<type>/<package>/agents/<agent-slug>/AGENT.md`
- do not create `agents/` under `skills/<skill-slug>/`; skill folders contain skill content only

Use this decision rule:

- if the agent routes across multiple skills or domains, put it in `agents/`
- if the agent belongs to one catalog package, put it in that package's `agents/` folder
- if the agent only makes sense next to one skill or one framework surface, keep it as a package-owned agent in that package's `agents/` folder

A minimal top-level layout:

```text
agents/
├── README.md
└── <agent-name>/
    ├── AGENT.md
    ├── scripts/       # optional
    ├── references/    # optional
    └── assets/        # optional
```

An agent file should:

- define the role clearly
- say when to invoke it
- list the catalog skills it is expected to orchestrate
- explain its boundaries and what it should hand off

Keep `AGENT.md` short. Use it for routing, triage, and bounded role behavior. Put deep framework notes, large decision tables, protocol details, and other heavy material in `references/` or in the paired skill instead of bloating the agent entry file.
Do not store agents as loose flat `.agent.md` source files in the repo; folder-per-agent is the canonical source layout here.

Current package-owned specialist examples:

- `catalog/Frameworks/Orleans/agents/dotnet-orleans-specialist/AGENT.md`
- `catalog/Frameworks/Microsoft-Agent-Framework/agents/agent-framework-router/AGENT.md`
- [`dotnet-data`](catalog/Frameworks/Entity-Framework-Core/agents/dotnet-data/AGENT.md) pairs `optimizing-ef-core-queries` with `sql-safety-and-tuning` when EF Core calls need SQL review. Keep the routing in the agent so both imported skills can refresh unchanged.

## README and Catalog

The source of truth is the scanned catalog tree in `catalog/<type>/<package>/`: package `manifest.json`, nested `skills/*/SKILL.md`, and nested `agents/*/AGENT.md`.

Package manifests also carry package-scope metadata:

- `links.repository` for the upstream repository URL
- `links.docs` for the primary documentation URL when known
- `links.nuget` for the representative NuGet package URL when known
- `credits` for packages imported from another repository: `author`, `authorType`, `authorUrl`, `license`, and `licenseUrl`. The importer writes it from `external-sources/imports/*.json`; do not edit it in `catalog/`

Keep the original project repository in `links.repository`, distinct from the catalog source. Public skill pages also expose project repository URLs explicitly referenced in `SKILL.md` and Markdown files under `references/`, including imported upstream content. Reference-only repositories are deduplicated by repository identity; their Markdown stays unchanged.

Nearest sibling skill or agent manifests carry entity-specific metadata:

- `skills/<skill>/manifest.json` for `version`, `category`, `packages`, or `package_prefix`
- `agents/<agent>/manifest.json` for future agent-scoped metadata when needed

The release catalog manifest is generated on demand in CI during release workflows.
Do not introduce or treat a checked-in aggregate catalog JSON file as the canonical source.

External upstream repositories are handled separately:

- `external-sources/vendir.yml` declares which repositories are synced into `external-sources/upstreams/`
- `external-sources/vendir.lock.yml` pins the resolved upstream SHAs
- `external-sources/imports/*.json` carries overrides-only import policy for vendored upstream plugins
- `scripts/import_external_catalog_sources.py` performs the normalization step

Do not maintain a second manual plugin registry in local config.
The importer auto-discovers upstream plugins from vendored `plugin.json` files and standard Claude plugin manifests at `.claude-plugin/plugin.json`, including repositories with a top-level `plugins/` directory. It also discovers canonical `.agents/skills/*/SKILL.md` and `.github/skills/*/SKILL.md` entries alongside plugins. Root `skills/*/SKILL.md` trees and a repository-root `SKILL.md` are discovered in repositories without plugin manifests. Repository-root skills carry only `SKILL.md`, `references/`, `scripts/`, and `assets/` into the skill payload and content fingerprint; repository notes and nested evaluation fixtures are excluded. Standalone versions come from vendored package metadata or the import config's `standaloneVersionFile`; unversioned sources use an explicit base guidance version in `standaloneVersion` plus a deterministic source-content fingerprint in SemVer build metadata, so changed upstream guidance is visible to installed-skill updates. For example, Roslynk imports its original `skills/roslynk` tree with its references and MIT license, while its catalog guidance version is independent of the NuGet tool version; the official .NET source uses its primary `plugins/dotnet/plugin.json` version. `docsRoot` builds package documentation links from each discovered source path, including standalone skill directories. It uses `external-sources/imports/*.json` only for local policy such as type, category, package naming, compatibility, and skill-level package trigger overrides. Imported `SKILL.md`, `AGENT.md`, and supporting skill content should be copied verbatim from upstream rather than rewritten locally.

Keep the transport broad enough to include all real skill roots. New plugins and tasks must not need a manual registry entry; add overrides only when their classification or package signals need refinement. Keep upstream repository-maintenance prerequisites explicit in compatibility metadata. Test fixtures are not installable skills. New package-aware skills must include focused recommendation and automatic-install regression coverage; multiple package signals must resolve to one canonical skill. Avalonia is an example of manifest-driven detection using explicit package ids plus the `Avalonia.` family prefix. Regression coverage verifies complete official-source coverage, byte-preserving copies, added plugins and tasks, changed guidance, and removal of retired skills and packages.

The repository's `.gitattributes` preserves upstream snapshot and catalog payload line endings so Git does not rewrite imported bytes during checkout or staging.

For [Game Mechanics](external-sources/imports/game-mechanics-skill.json), edit the [local guide](external-sources/imports/game-mechanics-skill/skills/game-mechanics/SKILL.md) and run `bash scripts/sync_external_catalog_sources.sh --locked`. The [reference-only workflow](external-sources/README.md) keeps the original text out of the distribution and pins its URL and checksum in the installed guide.

Upstream Agent Skills may include a nested YAML `metadata` block. Both catalog scanners leave that block opaque and preserve it in the installed skill payload; its nested keys do not become catalog fields. Keep local version, category, compatibility, and package signals in the sibling manifest.

For imported official upstream skills, keep the upstream skill or agent id unless there is a real compatibility reason to rename it.

Do not add generated catalog tables to `README.md`. The browsable catalog is published at [skills.managed-code.com](https://skills.managed-code.com/).

The README Skills badge and bounded `CATALOG SUMMARY` block are generated with `python3 scripts/generate_catalog.py --update-readme`. The nightly release refreshes and commits these counts before building and packing the tools, then publishes the same commit to the site. The landing page computes the same statistics from the scanned catalog. NuGet package counts deduplicate explicit package ids case-insensitively; family prefixes do not represent a finite package count. Mark npm-only skill package signals with `"package_ecosystem": "npm"` in the sibling skill manifest and any upstream import override so they are excluded from NuGet statistics and the NuGet directory.

Instead:

1. Edit package metadata in the package `manifest.json`, and edit trigger metadata in the nearest sibling `skills/<skill>/manifest.json` or `agents/<agent>/manifest.json`
2. If you changed vendored upstream content, run:

```bash
bash scripts/sync_external_catalog_sources.sh
```

3. Validate the scanned catalog and render a local site preview:

```bash
python3 scripts/generate_catalog.py --validate-only
python3 scripts/generate_pages.py
```

The site preview is written to:

- `artifacts/github-pages/`

To export a transient machine-readable release manifest explicitly:

```bash
python3 scripts/generate_catalog.py --manifest-output /path/to/dotnet-skills-manifest.json
```

## Dotnet Tool Distribution

This repository publishes three installable `.NET` tools for consumers of the catalog:

- `dotnet-skills`
  - package id: `dotnet-skills`
  - command name: `dotnet-skills`
  - CLI shape: `dotnet skills ...`
- `dotnet-agents`
  - package id: `dotnet-agents`
  - command name: `dotnet-agents`
  - CLI shape: `dotnet agents ...`
- `agents`
  - package id: `agents`
  - command name: `agents`
  - CLI shape: `agents ...`

The tools are for distribution of the catalog itself, not for general repo maintenance.
`dotnet-skills` uses remote GitHub catalog releases by default and only falls back to the bundled catalog when remote sync is unavailable.
`dotnet-agents` and `agents` are the dedicated agent-only surfaces and install only bundled repo-owned orchestration agents.
Do not trigger ad-hoc publish runs for every merge; the unified `04:00` UTC release workflow publishes the tool, catalog release, and site together.

CLI naming rule:

- keep repo-authored canonical skill IDs in the catalog clean and prefix-free where possible
- allow vendir-imported official upstream skills to preserve their upstream ids
- use the canonical skill id directly in commands, for example `dotnet skills install aspire`
- treat the canonical skill id as the stable user-facing install surface in `skills/`

Agent target rule:

- support shared Agents, Codex, Claude, Copilot, Gemini, Junie, and Grok Build target layouts through `--agent`
- support global or repository-local installation through `--scope`
- when `.agents` exists, prefer its shared `skills` and `agents` targets; otherwise auto-detect native client roots in this order: `.codex`, `.claude`, `.github`, `.gemini`, `.junie`, `.grok`, and fall back to `.agents` when none exist
- keep `--target` as an explicit override when a caller wants a custom path, including agent commands
- copy skills as native skill directories for every supported CLI; do not generate Claude-specific skill adapters
- for Codex, use `.codex/skills` and `.codex/agents` for project installs, and `$CODEX_HOME/skills` and `$CODEX_HOME/agents` (default `~/.codex/...`) for global installs
- for Claude, use `.claude/skills` and `.claude/agents` for project installs, and `~/.claude/skills` and `~/.claude/agents` for global installs
- for Copilot, use `.github/skills` and `.github/agents` for project installs, and `~/.copilot/skills` and `~/.copilot/agents` for global installs
- for Gemini, use `.gemini/skills` and `.gemini/agents` for project installs, and `~/.gemini/skills` and `~/.gemini/agents` for global installs
- for Junie, use `.junie/skills` and `.junie/agents` for project installs, and `~/.junie/skills` and `~/.junie/agents` for global installs
- for Grok Build, use `.grok/skills` and `.grok/agents` for project installs, and `~/.grok/skills` and `~/.grok/agents` for global installs
- treat `.agents/skills` and `.agents/agents` as portable shared targets; do not map them to Codex
- when an agent command uses `--target` without `--agent`, generate the portable Markdown format; require an explicit platform only for a platform-specific adapter
- honor `DOTNET_SKILLS_DEFAULT_TARGET`, `DOTNET_AGENTS_DEFAULT_TARGET`, and `AGENTS_DEFAULT_TARGET`; explicit `--target` remains the highest-precedence override
- when installing Codex globally, honor `CODEX_HOME` for both skills and agents

Publishing is handled by [`.github/workflows/publish-catalog.yml`](.github/workflows/publish-catalog.yml).

Preferred publish model:

1. Add the `NUGET_API_KEY` repository secret
2. Keep the same manual base version in [`cli/ManagedCode.DotnetSkills/ManagedCode.DotnetSkills.csproj`](cli/ManagedCode.DotnetSkills/ManagedCode.DotnetSkills.csproj), [`cli/ManagedCode.DotnetAgents/ManagedCode.DotnetAgents.csproj`](cli/ManagedCode.DotnetAgents/ManagedCode.DotnetAgents.csproj), and [`cli/ManagedCode.Agents/ManagedCode.Agents.csproj`](cli/ManagedCode.Agents/ManagedCode.Agents.csproj) as `<VersionPrefix>major.minor</VersionPrefix>`
3. Let [`.github/workflows/publish-catalog.yml`](.github/workflows/publish-catalog.yml) publish automatically at `04:00` UTC after merges to `main`, or trigger it manually only for a backfill or rerun

The workflow resolves the publish version in CI as `<VersionPrefix>.<GITHUB_RUN_NUMBER>` and pushes the produced `.nupkg` files to NuGet. For example, a checked-in `0.0` base version becomes `0.0.412` on run `412`.

## Catalog Releases

The nightly release workflow also handles catalog and site publishing. It includes:

- building and publishing the `catalog-v*` release assets
- generating `artifacts/github-pages`
- deploying GitHub Pages in the same release run

Rules:

- catalog release tags must use `catalog-v<version>`
- the automatic catalog version format is `<year>.<month>.<day>.<daily-build-index>`, for example `2026.3.15.0`
- the daily build index is UTC-based: first release for that UTC date is `.0`, second is `.1`, and so on
- the normal flow is automatic by schedule; do not treat manual dispatch as the primary release path
- the workflow generates fresh catalog outputs in CI by scanning `catalog/<type>/<package>/manifest.json` with nested `skills/*/SKILL.md` and `agents/*/AGENT.md`
- the tool resolves the latest remote catalog from the newest non-draft `catalog-v*` GitHub release
- the workflow uploads two assets:
  - `dotnet-skills-manifest.json`
  - `dotnet-skills-catalog.zip`
- if you need a backfill or emergency rerun, `workflow_dispatch` may still provide an explicit `catalog_version`
- use `dotnet skills sync --catalog-version <version>` only when you intentionally need to validate a pinned catalog release after it is published

If you change the tool:

```bash
dotnet build dotnet-skills.slnx
dotnet test dotnet-skills.slnx
dotnet pack dotnet-skills.slnx -c Release
```

Unit and integration tests run in CI alongside installability smoke tests.
Do not use a local `dotnet tool install --add-source artifacts/nuget ...` loop as the normal contributor workflow.

If you change the catalog release flow, also check:

```bash
dotnet skills list --bundled --local
dotnet skills sync --catalog-version <version>
```

Official references:

- [Create a .NET tool](https://learn.microsoft.com/en-us/dotnet/core/tools/global-tools-how-to-create)
- [NuGet Trusted Publishers](https://learn.microsoft.com/en-us/nuget/nuget-org/trusted-publishers)
- [Create a package using MSBuild](https://learn.microsoft.com/en-us/nuget/create-packages/creating-a-package-msbuild)
- [Publish packages with `dotnet nuget push`](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-nuget-push)
- [GitHub REST API for releases](https://docs.github.com/en/rest/releases/releases)

## Upstream Watch Entries

If you add a project to the watch list:

1. Add an entry to the right list in the relevant shard under [`.github/upstream-watch*.json`](.github/)
2. Map it to the affected catalog skills
3. Add `match_tag_regex` if the repository publishes multiple release streams
4. Validate the config:

```bash
python3 scripts/upstream_watch.py --validate-config
```

5. Refresh the baseline:

```bash
python3 scripts/upstream_watch.py --sync-state-only
```

For a safe preview:

```bash
python3 scripts/upstream_watch.py --dry-run
```

### Which File Do I Edit?

Keep it simple:

- keep [`.github/upstream-watch.json`](.github/upstream-watch.json) as the base watch file
- edit the relevant shard such as `upstream-watch.ai.json`, `upstream-watch.data.json`, `upstream-watch.platform.json`, or `upstream-watch-agent-framework.json`
- keep shard names semantic and review-friendly
- do not create numbered fragments or `.d` directory indirection

- add GitHub repositories to `github_releases`
- add docs pages to `documentation`
- map each entry to the relevant catalog skills
- keep optional fields for exceptions only

### What Happens After I Add A Watch?

The nightly runner compares watched sources with the last successful baseline
and synchronizes the repositories configured in `external-sources/vendir.yml`.
The importer discovers and copies their skill and agent trees using
`external-sources/imports/*.json` overrides. See [nightly refresh setup](docs/nightly-refresh.md).
Ordinary updates go directly to a validated PR and automatic merge. Only failures,
including a refused automatic merge, create an issue. CI uses locked references
so verification does not advance the upstream snapshot again.

```mermaid
flowchart LR
  A["Edit upstream-watch.json or a named upstream-watch.<domain>.json shard"] --> B["Run scripts/upstream_watch.py --validate-config"]
  B --> C["Run scripts/upstream_watch.py --sync-state-only once"]
  C --> D["Commit the config and state baseline"]
  D --> E["00:17 UTC upstream-watch.yml checks sources"]
  E --> F["Changed sources go directly to the refresh artifact"]
  F --> G["Refresh linked skills and create a catalog PR"]
  G --> H["Validate exact commit, then automatically merge"]
  H --> I["04:00 UTC release publishes unreleased changes"]
```

### GitHub Release Watch Example

Use the same `source` field for every watch.
Point it at a GitHub repository when you want automation to watch releases:

```json
{
  "source": "https://github.com/myvendor/MyProject",
  "skills": [
    "dotnet-myproject"
  ]
}
```

The watcher fills in the rest at runtime.
Add `match_tag_regex` only when the repo publishes multiple streams and you need the .NET-facing tags only:

```json
{
  "source": "https://github.com/myvendor/MyProject",
  "match_tag_regex": "^dotnet-",
  "skills": [
    "dotnet-myproject"
  ]
}
```

### Documentation Watch Example

Point `source` at a documentation page when you want automation to watch docs:

```json
{
  "source": "https://learn.microsoft.com/example/myproject/overview",
  "skills": [
    "dotnet-myproject"
  ]
}
```

### Required Fields

For normal config entries, every watch entry must define:

- `source`
- `skills`

The watcher derives `kind`, `id`, `name`, source coordinates, and default `notes`.
You can still override those fields explicitly, but do it only when the default output would be unclear.
Changed documentation pages are deduplicated by affected skill. No issue is created for an ordinary upstream update.

For project-specific libraries, the `skills` list must point to the dedicated project skill.
Do not use umbrella skills such as `dotnet`, `architecture`, or `orleans` as placeholders for a concrete library watch.

### Commands To Run After Editing Watches

After editing the relevant [`.github/upstream-watch*.json`](.github/) shard, and [`.github/upstream-watch.json`](.github/upstream-watch.json) if you changed shared metadata:

```bash
python3 scripts/upstream_watch.py --validate-config
python3 scripts/upstream_watch.py --sync-state-only
python3 scripts/upstream_watch.py --dry-run
```

What each command is for:

- `--validate-config`: validates the config shape and derived watches without contacting upstream sources
- `--sync-state-only`: records the current upstream values as the new baseline without opening issues
- `--dry-run`: shows what the watcher would do before CI runs it for real

## Before Opening A PR

Run the relevant checks:

```bash
python3 -m py_compile scripts/generate_catalog.py scripts/upstream_watch.py
python3 scripts/generate_catalog.py --validate-only
python3 scripts/upstream_watch.py --validate-config
python3 scripts/upstream_watch.py --dry-run
```

When skill behavior or routing changed, also inspect and validate the local
SkillOpt dynamic-evaluation lane:

```bash
python3 scripts/skillopt_catalog.py coverage
python3 scripts/skillopt_catalog.py validate
```

Run the covered model-backed suites only when the change needs behavioral
evidence and the chosen backend is available. The runner is a dry-run and does
not edit catalog skills:

```bash
.venv-skillopt/bin/python scripts/skillopt_catalog.py run --covered --backend codex --progress
```

See [`docs/skillopt-catalog-evaluation.md`](docs/skillopt-catalog-evaluation.md)
for task-set authoring, coverage semantics, installation, data boundaries, and
cost controls.

If you changed the watch config:

```bash
python3 scripts/upstream_watch.py --sync-state-only
```

## Catalog Categories

Categories are read from sibling skill manifests and discovered by the catalog scanner. Reuse the appropriate existing category, such as `Core`, `Web`, `Desktop`, `Testing`, or `Migration`, instead of editing a hardcoded list. Categories describe individual skills; public Collections and lanes group them by workflow.

## Final Rule

Please add your projects and write skills for them.

If your library matters to the `.NET` ecosystem, the skill should explain clearly:

- what it is
- why it exists
- how to use it in a concrete project
- when to choose it

That is the standard this repository is trying to enforce.
