# Portable LaTeX Compiler Setup (`P7.01`)

## Overview
Phase `P7.01` installs and integrates an isolated, zero-shell-escape LaTeX compilation pipeline strictly confined to `E:` storage (`E:\JobOS_Tools\Tectonic` & `E:\JobOS_Cache\`) so `C:` free space stays untouched.

## Verified Compiler Binary & E: Layout
- **Primary Compiler Selected:** Tectonic `0.17.0` (`tectonic@0.17.0`)
- **Official Source Archive:** `https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%400.17.0/tectonic-0.17.0-x86_64-pc-windows-msvc.zip`
- **Verified Archive SHA-256:** `f61ce51f0b0ade1015b7de7ef368541c5424e9756ecbd0d7af97d6d48030845f`
- **Installed Executable:** `E:\JobOS_Tools\Tectonic\tectonic.exe` (`51,538,432` bytes, `sha256: 99ffcfdbf1ebf8bdda9e791942e3d06aedb12463fddc33f07de6f5211c8bf08d`)
- **Cache Path (`TECTONIC_CACHE_DIR`):** `E:\JobOS_Cache\tectonic`
- **Temp Build Workspace (`TMP`/`TEMP`):** `E:\JobOS_Cache\latex_tmp`
- **Compiler Logs & Metadata:** `D:\JobOS_Data\System\LaTeX\compiler_setup.json`
- **Fallback Compiler Supported:** MiKTeX Portable (`E:\JobOS_Tools\MiKTeXPortable\texmfs\install\miktex\bin\x64\pdflatex.exe`, invoked strictly with `-no-shell-escape -interaction=nonstopmode`)
- **C: Drive Isolation:** Confirmed `C:\Users\vanshkumar\AppData\Local\Tectonic` does not exist (`c_drive_clean: true`).

## Security Controls
1. **Untrusted Mode:** Runs Tectonic exclusively via `-X compile --untrusted --keep-logs --outdir <isolated_out> <work_tex>` with `shell=False` (`--shell-escape` is never passed).
2. **Pre-Compile Static Scanner (`scan_tex_security`):** Rejects `\write18`, `shell-escape`, `\openout`, `\openin`, `\immediate\write`, absolute `\input`/`\include`/`\includegraphics`, `..` path traversal, and escaping symlinks before touching the compiler binary.
3. **Environment Scrubbing:** Strips API keys/tokens (`GEMINI_API_KEY`, `GITHUB_TOKEN`, `ADZUNA_*`, etc.) from the subprocess environment.
4. **Source Immutability:** Copies only approved asset extensions (`.tex`, `.cls`, `.sty`, `.bib`, `.bst`, images) into a disposable temp workspace under `E:\JobOS_Cache\latex_tmp` and checks source `.tex` SHA-256 before and after every compile.

## Current Bundle & Original Resume Prerequisites

> **Exact Status Taxonomy (`P7.01`):**
> - **Implementation completed:** Portable Tectonic runner, security scanner, and API/UI routes (`0025_latex_compiler.sql`, `/api/v1/resumes/compiler/*`) are complete.
> - **Automated tests passed:** Isolated unit & smoke-compile tests pass (`test_p7_01_latex_compiler.py`).
> - **Manual operational prerequisite pending:** TeXLive bundle warm-up on `E:\JobOS_Cache\tectonic` and upload of your original `.tex`/`.pdf` resume pair in `/resumes`.
> - **Real-user baseline compilation not yet verified:** End-to-end compilation against your uploaded master resume will only be marked `Verified` after running **Test Original Resume** cleanly.

1. **TeXLive Bundle Cache Warm-Up (`bundle_cached: false` in sandbox):** Inside the Windows agent sandbox, Tectonic's Windows Schannel TLS cannot validate the temporary HTTPS proxy certificate when fetching `https://relay.fullyjustified.net/default_bundle_v33.tar.index.gz`. Run one normal non-sandboxed PowerShell compile once to populate `E:\JobOS_Cache\tectonic`:
   ```powershell
   $env:TECTONIC_CACHE_DIR="E:\JobOS_Cache\tectonic"
   $env:TMP="E:\JobOS_Cache\latex_tmp"
   $env:TEMP="E:\JobOS_Cache\latex_tmp"
   E:\JobOS_Tools\Tectonic\tectonic.exe -X compile --untrusted path\to\your\resume.tex -o E:\JobOS_Cache\latex_tmp
   ```
2. **Original Resume Upload (`awaiting_original_resume`):** Zero resume pairs currently exist in `D:\JobOS_Data\Career_Vault\`. Upload your master `.tex` and `.pdf` resume on the **Resume Vault** (`/resumes`) page and run **Test Original Resume** to execute the live baseline template compilation & visual preview check.

## API Endpoints (`/api/v1`)
- `GET /resumes/compiler/status` — Probe compiler path, version, SHA-256, `E:` cache state, Poppler availability, and prerequisites.
- `POST /resumes/compiler/smoke-test` — Compile a standalone minimal test document inside isolated `E:` temp space.
- `POST /resumes/compiler/baseline-original` — Locate uploaded `.tex` + `.pdf`, compile isolated copy, and compare page counts & extracted text.
- `GET /resumes/compiler/runs` — List recent compiler verification records.
