# RAG Runtime Precondition Docs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Document that Milvus RAG database generation is a required precondition before normal travel-plan generation.

**Architecture:** This is a docs-only change. The README explains the operator-facing setup requirement, while the latest agent-first design spec records the architecture contract for future implementers. No runtime code, tests, or configuration behavior changes are part of this plan.

**Tech Stack:** Markdown, PowerShell, Git.

## Global Constraints

- The prepared Milvus RAG collection is a required precondition for normal travel-plan generation.
- Offline indexing reads `ref_info/travel_guide.xlsx`, chunks and embeds source content, and writes vectors and metadata to Milvus.
- Runtime trip generation may only embed the current retrieval query and search the prepared Milvus collection.
- Runtime trip generation must not read `ref_info/travel_guide.xlsx`.
- Runtime trip generation must not chunk source documents.
- Runtime trip generation must not upsert document vectors.
- Offline RAG indexing must not be exposed as an agent tool.
- Runtime trip generation must not automatically rebuild the RAG index as a fallback.
- Do not modify Python, Rust, TypeScript, Vue, or configuration files for this docs-only plan.

---

## File Structure

- `README.md`: operator-facing setup and runtime prerequisite documentation.
- `docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md`: latest agent-first architecture/design contract.

No files should be created besides this plan. No source code files should be edited.

### Task 1: README Runtime Prerequisite

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: existing `Run and verify` and `Credentials and protocol` README sections.
- Produces: a `Runtime prerequisites` README section that later tasks and users can point to as the canonical operator setup rule.

- [ ] **Step 1: Open the README**

Run: `Get-Content -LiteralPath 'README.md'`

Expected: output contains the `Run and verify` section, the build command `npm.cmd --prefix apps/desktop run build`, and the `Credentials and protocol` section.

- [ ] **Step 2: Add the runtime prerequisite section**

Insert this Markdown immediately after the frontend build command block and before `## Credentials and protocol`:

````markdown
## Runtime prerequisites

Before generating travel plans, prepare the Milvus RAG collection from the local
travel guide spreadsheet:

```powershell
D:\\anaconda\\envs\\langchain1.2\\python.exe -m travel_planner_agent.rag.index_travel_guide
```

This RAG database generation step is a required precondition for normal plan
generation. Runtime trip generation may query only the prepared Milvus
collection. It must not read `ref_info/travel_guide.xlsx`, chunk source
documents, upsert document vectors, or automatically rebuild the RAG index.
````

- [ ] **Step 3: Verify the README wording**

Run: `Select-String -Path 'README.md' -Pattern 'Runtime prerequisites','required precondition','index_travel_guide','automatically rebuild'`

Expected: all four patterns are found in `README.md`.

- [ ] **Step 4: Commit the README change**

Run:

```powershell
git add README.md
git commit -m "docs: document RAG runtime prerequisite"
```

Expected: commit succeeds and `README.md` is included in the commit.

### Task 2: Agent-First Design Runtime Preconditions

**Files:**
- Modify: `docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md`

**Interfaces:**
- Consumes: latest agent-first design document with `Non-Goals` and `Architecture` sections.
- Produces: a `Runtime Preconditions` design section that defines the RAG preparation contract for future implementation work.

- [ ] **Step 1: Open the latest agent-first design spec**

Run: `Get-Content -LiteralPath 'docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md'`

Expected: output contains `## Non-Goals`, `- Rebuilding the RAG index during normal plan generation.`, and `## Architecture`.

- [ ] **Step 2: Add the runtime preconditions section**

Insert this Markdown immediately after the `Non-Goals` list and before `## Architecture`:

````markdown
## Runtime Preconditions

The prepared Milvus RAG collection is a required precondition for normal travel-plan generation. Before users rely on the generator, the offline indexing command must read `ref_info/travel_guide.xlsx`, chunk and embed the source content, and write the resulting vectors and metadata to Milvus.

Normal trip generation is not responsible for preparing this database. It may only embed the current retrieval query and search the prepared Milvus collection. It must not read `ref_info/travel_guide.xlsx`, chunk source documents, upsert document vectors, expose offline indexing as an agent tool, or automatically rebuild the RAG index as a fallback.
````

- [ ] **Step 3: Verify the design wording**

Run: `Select-String -Path 'docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md' -Pattern 'Runtime Preconditions','required precondition','expose offline indexing as an agent tool','automatically rebuild'`

Expected: all four patterns are found in `docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md`.

- [ ] **Step 4: Commit the design spec change**

Run:

```powershell
git add docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md
git commit -m "docs: add RAG precondition to agent design"
```

Expected: commit succeeds and `docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md` is included in the commit.

### Task 3: Documentation Consistency Verification

**Files:**
- Verify: `README.md`
- Verify: `docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md`

**Interfaces:**
- Consumes: Task 1 README section and Task 2 design section.
- Produces: verified docs-only change set with consistent RAG precondition language.

- [ ] **Step 1: Check Markdown whitespace**

Run: `git diff --check -- README.md docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md`

Expected: exit code 0. Git may warn about LF-to-CRLF conversion on Windows; that warning is acceptable if there are no whitespace errors.

- [ ] **Step 2: Confirm no source files are staged or modified by this plan**

Run: `git status --short`

Expected: the docs plan changes only include `README.md`, `docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md`, and this plan file. Existing unrelated worktree changes may appear, but implementation should not stage or commit unrelated files.

- [ ] **Step 3: Review the final diff**

Run: `git diff -- README.md docs/superpowers/specs/2026-07-18-agent-first-travel-butler-design.md`

Expected: the diff adds the README `Runtime prerequisites` section and the design spec `Runtime Preconditions` section. The diff must not contain Python, Rust, TypeScript, Vue, package, lockfile, or environment changes.

- [ ] **Step 4: Commit this plan if it should be tracked**

Run:

```powershell
git add docs/superpowers/plans/2026-07-18-rag-runtime-precondition-docs.md
git commit -m "docs: plan RAG precondition documentation"
```

Expected: commit succeeds and only `docs/superpowers/plans/2026-07-18-rag-runtime-precondition-docs.md` is included in the commit.

## Self-Review

**Spec coverage:** This plan covers the README user-facing prerequisite, the latest agent-first design prerequisite, and verification that the work remains docs-only. It does not cover runtime enforcement because the user explicitly selected documentation/design preconditions.

**Placeholder scan:** The plan contains no TBD, TODO, "implement later", or unspecified test instructions.

**Type consistency:** No code types or function signatures are introduced. The only command reference is the existing offline indexing module `travel_planner_agent.rag.index_travel_guide`.
