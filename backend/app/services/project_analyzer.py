"""Pure static, non-executing source code, manifest, test, CI & README claim analyzer."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import tomllib
from typing import Any

ANALYZER_VERSION = "analyzer_v1.0"

_SKIP_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        "dist",
        "build",
        "coverage",
        ".next",
        ".vite",
    }
)

_EXT_LANG: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".sql": "SQL",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "CSS",
    ".md": "Markdown",
    ".tex": "LaTeX",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".sh": "Shell",
    ".ps1": "PowerShell",
}

_IMPORT_ALIASES: dict[str, str] = {
    "sklearn": "scikit-learn",
    "yaml": "pyyaml",
    "pil": "pillow",
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
    "cv2": "opencv-python",
    "pydantic_settings": "pydantic-settings",
    "sentence_transformers": "sentence-transformers",
    "google": "google-genai",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "httpx": "httpx",
    "pydantic": "pydantic",
    "sqlalchemy": "sqlalchemy",
    "psycopg": "psycopg",
    "psycopg2": "psycopg2",
    "pymongo": "pymongo",
    "redis": "redis",
    "torch": "torch",
    "tensorflow": "tensorflow",
    "transformers": "transformers",
    "langchain": "langchain",
    "ollama": "ollama",
    "openai": "openai",
    "pandas": "pandas",
    "numpy": "numpy",
    "flask": "flask",
    "django": "django",
    "pytest": "pytest",
    "playwright": "playwright",
    "selenium": "selenium",
    "pypdf": "pypdf",
    "sqlite3": "sqlite3",
}

_FRAMEWORK_TOPICS: dict[str, str] = {
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "react": "React",
    "next": "Next.js",
    "vue": "Vue",
    "vite": "Vite",
    "express": "Express",
    "tailwindcss": "TailwindCSS",
    "sqlalchemy": "SQLAlchemy",
    "torch": "PyTorch",
    "tensorflow": "TensorFlow",
    "scikit-learn": "scikit-learn",
    "transformers": "Transformers",
    "langchain": "LangChain",
    "ollama": "Ollama",
    "playwright": "Playwright",
}

_DB_TOPICS: dict[str, str] = {
    "sqlite3": "SQLite",
    "psycopg": "PostgreSQL",
    "psycopg2": "PostgreSQL",
    "asyncpg": "PostgreSQL",
    "pymysql": "MySQL",
    "pymongo": "MongoDB",
    "redis": "Redis",
    "sqlalchemy": "SQLAlchemy ORM",
}

_REQ_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*([<>=!~].+)?$")
_JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[\w*\s{},]+\s+from\s+)?|require\s*\(\s*)["']([^"'./][^"']*)["']""",
    re.MULTILINE,
)
_JS_ROUTE_RE = re.compile(r"\b(?:app|router)\.(get|post|put|patch|delete)\s*\(\s*['\"]([^'\"]+)", re.IGNORECASE)
_JS_TEST_CALL_RE = re.compile(r"\b(?:describe|it|test)\s*\(")
_PY_SQLITE_CONNECT_RE = re.compile(r"sqlite3\.connect|CREATE\s+TABLE", re.IGNORECASE)

_CLAIM_TECH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("python", re.compile(r"\bpython\b", re.I)),
    ("fastapi", re.compile(r"\bfastapi\b", re.I)),
    ("flask", re.compile(r"\bflask\b", re.I)),
    ("django", re.compile(r"\bdjango\b", re.I)),
    ("react", re.compile(r"\breact(?:\.js)?\b", re.I)),
    ("typescript", re.compile(r"\btypescript\b", re.I)),
    ("sqlite", re.compile(r"\bsqlite\b", re.I)),
    ("postgresql", re.compile(r"\bpostgres(?:ql)?\b", re.I)),
    ("mongodb", re.compile(r"\bmongo(?:db)?\b", re.I)),
    ("redis", re.compile(r"\bredis\b", re.I)),
    ("docker", re.compile(r"\bdocker\b", re.I)),
    ("kubernetes", re.compile(r"\bkubernetes|\bk8s\b", re.I)),
    ("pytorch", re.compile(r"\bpytorch\b", re.I)),
    ("tensorflow", re.compile(r"\btensorflow\b", re.I)),
    ("scikit-learn", re.compile(r"\bscikit[- ]?learn|\bsklearn\b", re.I)),
    ("transformers", re.compile(r"\btransformers|\bhuggingface\b", re.I)),
    ("langchain", re.compile(r"\blangchain\b", re.I)),
    ("ollama", re.compile(r"\bollama\b", re.I)),
    ("pytest", re.compile(r"\bpytest\b", re.I)),
    ("vitest", re.compile(r"\bvitest\b", re.I)),
    ("playwright", re.compile(r"\bplaywright\b", re.I)),
    ("ci", re.compile(r"\b(?:ci/cd|github\s+actions|continuous\s+integration)\b", re.I)),
    ("rest_api", re.compile(r"\b(?:rest\s*api|api\s+endpoints?|endpoints?)\b", re.I)),
    ("ml_inference", re.compile(r"\b(?:classification|classifier|inference|predict|prediction|model\s+training)\b", re.I)),
    ("unit_tests", re.compile(r"\b(?:unit\s+tests?|integration\s+tests?|test\s+suite|automated\s+tests?)\b", re.I)),
)
_PERF_CLAIM_RE = re.compile(r"\b(?:\d{2,3}(?:\.\d+)?%\s*(?:accuracy|f1|precision|recall|faster)|<\s*\d+\s*ms|real[- ]?time)\b", re.I)


@dataclass
class StaticDependencyDraft:
    name: str
    canonical_name: str
    version_spec: str | None
    scope: str
    package_manager: str
    manifest_rel_path: str
    used_in_code: bool = False
    import_evidence: list[str] = field(default_factory=list)


@dataclass
class StaticEvidenceDraft:
    evidence_type: str
    symbol_or_topic: str
    file_rel_path: str
    symbol_name: str | None
    line_start: int | None
    line_end: int | None
    explanation: str
    confidence: str = "high"


@dataclass
class StaticTestEvidenceDraft:
    framework: str
    category: str
    file_rel_path: str
    execution_status: str = "not_executed_static_only"


@dataclass
class ReadmeClaimDraft:
    claim_type: str
    section_name: str | None
    claim_text: str
    extracted_keywords: list[str]
    verification_status: str
    confidence: str
    evidence_summary: str
    evidence_refs: list[dict[str, Any]]


@dataclass
class StaticRepoAnalysisResult:
    total_files: int
    total_loc: int
    languages: list[dict[str, Any]]
    primary_architecture: str
    detected_frameworks: list[str]
    detected_databases: list[str]
    entry_points: list[str]
    api_endpoints_count: int
    has_frontend: bool
    has_backend: bool
    has_docker: bool
    has_ci: bool
    test_status_note: str
    file_hashes: dict[str, str]
    readme_present: bool
    readme_sha256: str | None
    overall_evidence_confidence: str
    summary_text: str
    dependencies: list[StaticDependencyDraft]
    code_evidence: list[StaticEvidenceDraft]
    test_evidence: list[StaticTestEvidenceDraft]
    readme_claims: list[ReadmeClaimDraft]
    detected_skill_candidates: dict[str, dict[str, str]]  # canonical -> {display, from, excerpt, file}


def _safe_walk_files(repo_root: Path, *, max_files: int = 1800) -> list[Path]:
    resolved_root = repo_root.resolve()
    collected: list[Path] = []
    for root, dirs, files in os.walk(resolved_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for fn in sorted(files):
            if len(collected) >= max_files:
                return collected
            cand = Path(root) / fn
            try:
                resolved_cand = cand.resolve(strict=False)
                resolved_cand.relative_to(resolved_root)
            except (OSError, ValueError):
                continue
            if resolved_cand.is_file():
                collected.append(resolved_cand)
    return collected


def _canonical_pkg(raw: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "", raw.strip().lower()).replace("_", "-")


def _parse_requirements_txt(rel: str, text: str) -> list[StaticDependencyDraft]:
    out: list[StaticDependencyDraft] = []
    low_rel = rel.lower()
    scope = "dev" if any(k in low_rel for k in ("dev", "test", "lint")) else "runtime"
    for line in text.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped or stripped.startswith(("-", "git+", "http://", "https://")):
            continue
        base = stripped.split("[", 1)[0].split(";", 1)[0].strip()
        m = _REQ_LINE_RE.match(base)
        if not m:
            continue
        name = m.group(1)
        spec = (m.group(2) or "").strip() or None
        out.append(
            StaticDependencyDraft(
                name=name,
                canonical_name=_canonical_pkg(name),
                version_spec=spec,
                scope=scope,
                package_manager="pip",
                manifest_rel_path=rel,
            )
        )
    return out


def _parse_pyproject_toml(rel: str, text: str) -> list[StaticDependencyDraft]:
    out: list[StaticDependencyDraft] = []
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return out

    def _add_dep_str(raw: str, scope: str, pm: str) -> None:
        base = raw.split("[", 1)[0].split(";", 1)[0].strip()
        m = _REQ_LINE_RE.match(base)
        if not m:
            return
        name = m.group(1)
        out.append(
            StaticDependencyDraft(
                name=name,
                canonical_name=_canonical_pkg(name),
                version_spec=(m.group(2) or "").strip() or None,
                scope=scope,
                package_manager=pm,
                manifest_rel_path=rel,
            )
        )

    proj = data.get("project") if isinstance(data.get("project"), dict) else {}
    for d in proj.get("dependencies") or []:
        if isinstance(d, str):
            _add_dep_str(d, "runtime", "uv/pep621")
    opt_deps = proj.get("optional-dependencies") if isinstance(proj.get("optional-dependencies"), dict) else {}
    for grp, items in opt_deps.items():
        if isinstance(items, list):
            for d in items:
                if isinstance(d, str):
                    _add_dep_str(d, "dev" if "dev" in str(grp).lower() or "test" in str(grp).lower() else "optional", "uv/pep621")
    dep_groups = data.get("dependency-groups") if isinstance(data.get("dependency-groups"), dict) else {}
    for grp, items in dep_groups.items():
        if isinstance(items, list):
            for d in items:
                if isinstance(d, str):
                    _add_dep_str(d, "dev" if "dev" in str(grp).lower() or "test" in str(grp).lower() else "optional", "uv/pep735")

    poetry = data.get("tool", {}).get("poetry", {}) if isinstance(data.get("tool"), dict) else {}
    if isinstance(poetry, dict):
        for pkg, spec in (poetry.get("dependencies") or {}).items():
            if isinstance(pkg, str) and pkg.lower() != "python":
                out.append(
                    StaticDependencyDraft(
                        name=pkg,
                        canonical_name=_canonical_pkg(pkg),
                        version_spec=str(spec) if isinstance(spec, str) else None,
                        scope="runtime",
                        package_manager="poetry",
                        manifest_rel_path=rel,
                    )
                )
        for pkg, spec in (poetry.get("dev-dependencies") or {}).items():
            if isinstance(pkg, str):
                out.append(
                    StaticDependencyDraft(
                        name=pkg,
                        canonical_name=_canonical_pkg(pkg),
                        version_spec=str(spec) if isinstance(spec, str) else None,
                        scope="dev",
                        package_manager="poetry",
                        manifest_rel_path=rel,
                    )
                )
    return out


def _parse_package_json(rel: str, text: str, *, has_pnpm: bool, has_yarn: bool) -> tuple[list[StaticDependencyDraft], dict[str, str]]:
    out: list[StaticDependencyDraft] = []
    scripts: dict[str, str] = {}
    pm = "pnpm" if has_pnpm else ("yarn" if has_yarn else "npm")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return out, scripts
    if not isinstance(data, dict):
        return out, scripts
    for sec, scope in (("dependencies", "runtime"), ("devDependencies", "dev"), ("peerDependencies", "optional")):
        blk = data.get(sec)
        if isinstance(blk, dict):
            for name, ver in blk.items():
                if isinstance(name, str):
                    out.append(
                        StaticDependencyDraft(
                            name=name,
                            canonical_name=name.strip().lower(),
                            version_spec=str(ver) if isinstance(ver, str) else None,
                            scope=scope,
                            package_manager=pm,
                            manifest_rel_path=rel,
                        )
                    )
    raw_scripts = data.get("scripts")
    if isinstance(raw_scripts, dict):
        scripts = {str(k): str(v) for k, v in raw_scripts.items()}
    return out, scripts


def analyze_repository_tree(repo_root: Path) -> StaticRepoAnalysisResult:
    """Statically inspect a repository tree via AST/JSON/TOML/regex without executing any file."""
    files = _safe_walk_files(repo_root)
    resolved_root = repo_root.resolve()

    lang_stats: dict[str, dict[str, int]] = {}
    file_hashes: dict[str, str] = {}
    total_loc = 0
    dependencies: list[StaticDependencyDraft] = []
    code_evidence: list[StaticEvidenceDraft] = []
    test_evidence: list[StaticTestEvidenceDraft] = []
    used_imports: dict[str, list[str]] = {}  # canonical pkg/module -> ["rel:line", ...]

    frameworks_seen: set[str] = set()
    databases_seen: set[str] = set()
    entry_points: list[str] = []
    api_endpoints_count = 0
    has_docker = False
    has_ci = False

    rel_paths = [f.relative_to(resolved_root).as_posix() for f in files]
    rel_set = set(rel_paths)
    has_pnpm = any(p.endswith("pnpm-lock.yaml") for p in rel_paths)
    has_yarn = any(p.endswith("yarn.lock") for p in rel_paths)
    js_scripts: dict[str, str] = {}

    readme_rel: str | None = None
    readme_text = ""
    readme_sha: str | None = None

    for f_path, rel in zip(files, rel_paths):
        try:
            size = f_path.stat().st_size
        except OSError:
            continue
        if size > 512 * 1024:
            continue
        try:
            raw_bytes = f_path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw_bytes:
            continue

        file_hashes[rel] = hashlib.sha256(raw_bytes).hexdigest()[:16]
        text = raw_bytes.decode("utf-8", errors="replace")
        loc = sum(1 for ln in text.splitlines() if ln.strip())
        total_loc += loc

        ext = f_path.suffix.lower()
        fname = f_path.name
        low_rel = rel.lower()
        lang = "Dockerfile" if fname.lower().startswith("dockerfile") else _EXT_LANG.get(ext)
        if lang:
            bucket = lang_stats.setdefault(lang, {"files": 0, "bytes": 0, "loc": 0})
            bucket["files"] += 1
            bucket["bytes"] += size
            bucket["loc"] += loc

        # README discovery (root preferred)
        if fname.lower().startswith("readme.") and (readme_rel is None or "/" not in rel):
            readme_rel = rel
            readme_text = text
            readme_sha = hashlib.sha256(raw_bytes).hexdigest()

        # Docker & CI config detection
        if fname.lower().startswith("dockerfile") or fname.lower() in {"docker-compose.yml", "docker-compose.yaml", "compose.yaml"}:
            has_docker = True
            code_evidence.append(
                StaticEvidenceDraft(
                    evidence_type="docker_config",
                    symbol_or_topic="docker",
                    file_rel_path=rel,
                    symbol_name=fname,
                    line_start=1,
                    line_end=min(20, len(text.splitlines())),
                    explanation="Container definition file present.",
                )
            )

        if low_rel.startswith(".github/workflows/") and ext in {".yml", ".yaml"}:
            has_ci = True
            fw = "github_actions"
            test_evidence.append(
                StaticTestEvidenceDraft(
                    framework=fw,
                    category="ci_workflow",
                    file_rel_path=rel,
                )
            )
            code_evidence.append(
                StaticEvidenceDraft(
                    evidence_type="ci_config",
                    symbol_or_topic="ci",
                    file_rel_path=rel,
                    symbol_name=fname,
                    line_start=1,
                    line_end=min(30, len(text.splitlines())),
                    explanation="GitHub Actions CI workflow definition present.",
                )
            )

        # Manifests parsing (never executing!)
        if fname.lower().startswith("requirements") and ext == ".txt":
            dependencies.extend(_parse_requirements_txt(rel, text))
        elif fname.lower() == "pyproject.toml":
            dependencies.extend(_parse_pyproject_toml(rel, text))
        elif fname.lower() == "package.json":
            deps, scr = _parse_package_json(rel, text, has_pnpm=has_pnpm, has_yarn=has_yarn)
            dependencies.extend(deps)
            js_scripts.update(scr)

        # Test file classification (static detection ONLY — never runs tests!)
        is_test_file = (
            "/tests/" in f"/{low_rel}"
            or "/test/" in f"/{low_rel}"
            or "/__tests__/" in f"/{low_rel}"
            or fname.lower().startswith("test_")
            or fname.lower().endswith("_test.py")
            or ".test." in fname.lower()
            or ".spec." in fname.lower()
        )
        if is_test_file and ext in {".py", ".ts", ".tsx", ".js", ".jsx"}:
            cat = (
                "e2e"
                if "e2e" in low_rel or "playwright" in text.lower()
                else "integration"
                if "integration" in low_rel
                else "unit"
            )
            fw = (
                "pytest"
                if (ext == ".py" and "pytest" in text.lower())
                else "unittest"
                if ext == ".py"
                else "vitest"
                if "vitest" in text.lower()
                else "playwright"
                if "playwright" in text.lower()
                else "jest"
                if _JS_TEST_CALL_RE.search(text)
                else "unknown"
            )
            test_evidence.append(
                StaticTestEvidenceDraft(framework=fw, category=cat, file_rel_path=rel)
            )

        # Static AST analysis for Python files
        if ext == ".py":
            if fname in {"main.py", "app.py", "server.py", "cli.py", "manage.py"} and rel not in entry_points:
                entry_points.append(rel)
            try:
                tree = ast.parse(text, filename=rel)
            except SyntaxError:
                continue

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0].lower()
                        canon = _IMPORT_ALIASES.get(top, top.replace("_", "-"))
                        used_imports.setdefault(canon, []).append(f"{rel}:{node.lineno}")
                        if top == "sqlite3":
                            databases_seen.add("SQLite")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0].lower()
                    canon = _IMPORT_ALIASES.get(top, top.replace("_", "-"))
                    used_imports.setdefault(canon, []).append(f"{rel}:{node.lineno}")
                    if top == "sqlite3":
                        databases_seen.add("SQLite")

                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for dec in node.decorator_list:
                        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                            attr = dec.func.attr.lower()
                            if attr in {"get", "post", "put", "patch", "delete", "route"}:
                                api_endpoints_count += 1
                                code_evidence.append(
                                    StaticEvidenceDraft(
                                        evidence_type="api_endpoint",
                                        symbol_or_topic="rest_api",
                                        file_rel_path=rel,
                                        symbol_name=node.name,
                                        line_start=node.lineno,
                                        line_end=getattr(node, "end_lineno", node.lineno),
                                        explanation=f"HTTP route handler @{attr} on function '{node.name}'.",
                                    )
                                )
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if node.func.id in {"FastAPI", "Flask"}:
                        frameworks_seen.add(node.func.id)
                        if rel not in entry_points:
                            entry_points.append(rel)
                        code_evidence.append(
                            StaticEvidenceDraft(
                                evidence_type="entry_point",
                                symbol_or_topic=node.func.id.lower(),
                                file_rel_path=rel,
                                symbol_name=node.func.id,
                                line_start=node.lineno,
                                line_end=node.lineno,
                                explanation=f"{node.func.id} application instance created.",
                            )
                        )

            if _PY_SQLITE_CONNECT_RE.search(text):
                databases_seen.add("SQLite")
                code_evidence.append(
                    StaticEvidenceDraft(
                        evidence_type="database_usage",
                        symbol_or_topic="sqlite",
                        file_rel_path=rel,
                        symbol_name=None,
                        line_start=1,
                        line_end=min(40, len(text.splitlines())),
                        explanation="Direct SQLite connection / DDL schema detected.",
                    )
                )

        # Static import & route scanning for JS/TS
        elif ext in {".ts", ".tsx", ".js", ".jsx"}:
            for m in _JS_IMPORT_RE.finditer(text):
                mod = m.group(1).strip()
                pkg = mod.split("/")[0] if not mod.startswith("@") else "/".join(mod.split("/")[:2])
                pkg_low = pkg.lower()
                used_imports.setdefault(pkg_low, []).append(f"{rel}:import")
                if pkg_low in _FRAMEWORK_TOPICS:
                    frameworks_seen.add(_FRAMEWORK_TOPICS[pkg_low])
            for rm in _JS_ROUTE_RE.finditer(text):
                api_endpoints_count += 1
                code_evidence.append(
                    StaticEvidenceDraft(
                        evidence_type="api_endpoint",
                        symbol_or_topic="rest_api",
                        file_rel_path=rel,
                        symbol_name=rm.group(2),
                        line_start=text[: rm.start()].count("\n") + 1,
                        line_end=text[: rm.start()].count("\n") + 1,
                        explanation=f"JS/TS route {rm.group(1).upper()} {rm.group(2)}.",
                    )
                )

        elif ext == ".sql" and re.search(r"CREATE\s+TABLE", text, re.I):
            databases_seen.add("SQLite / SQL Schema")
            code_evidence.append(
                StaticEvidenceDraft(
                    evidence_type="database_usage",
                    symbol_or_topic="sqlite",
                    file_rel_path=rel,
                    symbol_name=fname,
                    line_start=1,
                    line_end=min(30, len(text.splitlines())),
                    explanation="SQL DDL migration / schema file detected.",
                )
            )

    # Cross-reference declared dependencies against actual static imports!
    for dep in dependencies:
        ev_locs = used_imports.get(dep.canonical_name) or used_imports.get(
            dep.canonical_name.replace("-", "_")
        )
        if ev_locs:
            dep.used_in_code = True
            dep.import_evidence = sorted(set(ev_locs))[:8]
            if dep.canonical_name in _FRAMEWORK_TOPICS:
                frameworks_seen.add(_FRAMEWORK_TOPICS[dep.canonical_name])
            if dep.canonical_name in _DB_TOPICS:
                databases_seen.add(_DB_TOPICS[dep.canonical_name])

    # Record import-backed evidence for major frameworks & ML/DB libs even if no manifest exists
    for mod_key, locs in sorted(used_imports.items()):
        if mod_key in _FRAMEWORK_TOPICS:
            frameworks_seen.add(_FRAMEWORK_TOPICS[mod_key])
        if mod_key in _DB_TOPICS:
            databases_seen.add(_DB_TOPICS[mod_key])
        if mod_key in {
            "fastapi",
            "flask",
            "django",
            "scikit-learn",
            "torch",
            "tensorflow",
            "transformers",
            "langchain",
            "ollama",
            "react",
            "playwright",
            "sqlalchemy",
            "sqlite3",
        }:
            first_ref = locs[0]
            ref_file, _, ref_ln = first_ref.partition(":")
            code_evidence.append(
                StaticEvidenceDraft(
                    evidence_type=(
                        "ml_pipeline"
                        if mod_key in {"scikit-learn", "torch", "tensorflow", "transformers", "langchain", "ollama"}
                        else "framework_usage"
                    ),
                    symbol_or_topic=mod_key,
                    file_rel_path=ref_file,
                    symbol_name=mod_key,
                    line_start=int(ref_ln) if ref_ln.isdigit() else None,
                    line_end=int(ref_ln) if ref_ln.isdigit() else None,
                    explanation=f"Static import/usage of '{mod_key}' observed across {len(locs)} site(s).",
                )
            )

    total_lang_bytes = sum(v["bytes"] for v in lang_stats.values())
    languages_out = [
        {
            "language": lang,
            "file_count": vals["files"],
            "byte_count": vals["bytes"],
            "loc_count": vals["loc"],
            "pct": round((vals["bytes"] / total_lang_bytes) * 100.0, 1) if total_lang_bytes else 0.0,
        }
        for lang, vals in sorted(lang_stats.items(), key=lambda kv: -kv[1]["bytes"])
    ]

    has_frontend = any(f in frameworks_seen for f in {"React", "Vue", "Next.js", "Vite", "TailwindCSS"}) or any(
        l["language"] in {"TypeScript", "JavaScript"} and "tsx" in " ".join(rel_set).lower()
        for l in languages_out
    )
    has_backend = api_endpoints_count > 0 or any(
        f in frameworks_seen for f in {"FastAPI", "Flask", "Django", "Express"}
    ) or "Python" in {l["language"] for l in languages_out}
    if has_frontend and has_backend:
        arch = "Full-Stack Web Application"
    elif any(k in used_imports for k in ("scikit-learn", "torch", "tensorflow", "transformers")):
        arch = "ML / Applied AI Service" if api_endpoints_count > 0 else "ML / Data Science Project"
    elif has_backend:
        arch = "Backend API / Service" if api_endpoints_count > 0 else "Python CLI / Library"
    elif has_frontend:
        arch = "Frontend SPA"
    else:
        arch = "Repository / Tooling"

    test_files_cnt = sum(1 for te in test_evidence if te.category != "ci_workflow")
    if test_files_cnt > 0:
        test_note = (
            f"Statically detected {test_files_cnt} test file(s) "
            f"({'CI workflow present' if has_ci else 'no CI workflow detected'}). "
            "Execution status unknown — JobOS never executes repository tests automatically."
        )
    elif has_ci:
        test_note = "CI workflow detected; zero standalone test files detected; tests were not executed."
    else:
        test_note = "No test files or CI workflows detected statically."

    # README claim extraction & code-reality comparison
    readme_claims = _analyze_readme_claims(
        readme_text=readme_text,
        readme_rel=readme_rel,
        used_imports=used_imports,
        dependencies=dependencies,
        databases_seen=databases_seen,
        has_docker=has_docker,
        has_ci=has_ci,
        api_endpoints_count=api_endpoints_count,
        test_evidence=test_evidence,
        code_evidence=code_evidence,
        languages_set={l["language"].lower() for l in languages_out},
    )

    # Skill evidence suggestions backed strictly by code or manifests (user must confirm before verified!)
    skill_cands: dict[str, dict[str, str]] = {}
    for l in languages_out:
        if l["language"] in {"Python", "TypeScript", "JavaScript", "SQL"} and l["loc_count"] >= 5:
            cname = l["language"].lower()
            skill_cands[cname] = {
                "display_name": l["language"],
                "detected_from": "ast_import",
                "excerpt": f"{l['file_count']} source files ({l['loc_count']} LOC)",
                "file": "",
            }
    for dep in dependencies:
        if dep.canonical_name in _FRAMEWORK_TOPICS or dep.canonical_name in _DB_TOPICS or dep.used_in_code:
            display = _FRAMEWORK_TOPICS.get(dep.canonical_name) or _DB_TOPICS.get(dep.canonical_name) or dep.name
            cname = display.lower()
            skill_cands[cname] = {
                "display_name": display,
                "detected_from": "both" if dep.used_in_code else "dependency_manifest",
                "excerpt": (
                    f"Imported in {dep.import_evidence[0]} & listed in {dep.manifest_rel_path}"
                    if dep.used_in_code and dep.import_evidence
                    else f"Declared in {dep.manifest_rel_path} (no import evidence found yet)"
                ),
                "file": dep.manifest_rel_path,
            }

    confidence = "high" if (len(code_evidence) >= 2 and total_loc >= 30) else "medium" if total_loc >= 10 else "low"
    summary = (
        f"{arch}: {len(files)} files ({total_loc} LOC), "
        f"frameworks=[{', '.join(sorted(frameworks_seen)) or 'none'}], "
        f"tests={test_files_cnt} (static only)."
    )

    return StaticRepoAnalysisResult(
        total_files=len(files),
        total_loc=total_loc,
        languages=languages_out,
        primary_architecture=arch,
        detected_frameworks=sorted(frameworks_seen),
        detected_databases=sorted(databases_seen),
        entry_points=entry_points[:10],
        api_endpoints_count=api_endpoints_count,
        has_frontend=has_frontend,
        has_backend=has_backend,
        has_docker=has_docker,
        has_ci=has_ci,
        test_status_note=test_note,
        file_hashes=file_hashes,
        readme_present=readme_rel is not None,
        readme_sha256=readme_sha,
        overall_evidence_confidence=confidence,
        summary_text=summary,
        dependencies=dependencies,
        code_evidence=code_evidence,
        test_evidence=test_evidence,
        readme_claims=readme_claims,
        detected_skill_candidates=skill_cands,
    )


def _analyze_readme_claims(
    *,
    readme_text: str,
    readme_rel: str | None,
    used_imports: dict[str, list[str]],
    dependencies: list[StaticDependencyDraft],
    databases_seen: set[str],
    has_docker: bool,
    has_ci: bool,
    api_endpoints_count: int,
    test_evidence: list[StaticTestEvidenceDraft],
    code_evidence: list[StaticEvidenceDraft],
    languages_set: set[str],
) -> list[ReadmeClaimDraft]:
    if not readme_text or not readme_rel:
        return []

    declared_names = {d.canonical_name for d in dependencies}
    test_frameworks = {t.framework for t in test_evidence}
    non_ci_tests = [t for t in test_evidence if t.category != "ci_workflow"]
    ev_by_topic: dict[str, list[StaticEvidenceDraft]] = {}
    for ev in code_evidence:
        ev_by_topic.setdefault(ev.symbol_or_topic, []).append(ev)

    claims: list[ReadmeClaimDraft] = []
    current_section = "Overview"
    seen_texts: set[str] = set()

    for raw_line in readme_text.splitlines():
        ln = raw_line.strip()
        if not ln:
            continue
        if ln.startswith("#"):
            current_section = ln.lstrip("#").strip()[:100] or "Overview"
            continue
        # Strip markdown bullet prefix cleanly
        cleaned = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", ln).strip()
        cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
        if len(cleaned) < 12 or cleaned.startswith(("![", "[![", "---", "```")):
            continue
        if cleaned.lower() in seen_texts:
            continue
        seen_texts.add(cleaned.lower())

        matched_keywords: list[str] = []
        for kw, pat in _CLAIM_TECH_PATTERNS:
            if pat.search(cleaned):
                matched_keywords.append(kw)
        is_perf = bool(_PERF_CLAIM_RE.search(cleaned))

        if not matched_keywords and not is_perf:
            continue

        claim_type = (
            "performance"
            if is_perf
            else "testing"
            if any(k in matched_keywords for k in ("pytest", "vitest", "unit_tests"))
            else "deployment"
            if any(k in matched_keywords for k in ("docker", "kubernetes", "ci"))
            else "architecture"
            if "rest_api" in matched_keywords or "ml_inference" in matched_keywords
            else "technology"
        )

        supported_parts: list[str] = []
        missing_parts: list[str] = []
        contradictions: list[str] = []
        refs: list[dict[str, Any]] = []

        for kw in matched_keywords:
            if kw in languages_set or kw in used_imports or kw in ev_by_topic:
                supported_parts.append(kw)
                for ev in ev_by_topic.get(kw, [])[:2]:
                    refs.append({"file": ev.file_rel_path, "line": ev.line_start, "symbol": ev.symbol_name})
                for loc in (used_imports.get(kw) or [])[:2]:
                    fp, _, line_s = loc.partition(":")
                    refs.append({"file": fp, "line": int(line_s) if line_s.isdigit() else None})
            elif kw == "rest_api" and api_endpoints_count > 0:
                supported_parts.append(f"rest_api ({api_endpoints_count} routes)")
                for ev in ev_by_topic.get("rest_api", [])[:2]:
                    refs.append({"file": ev.file_rel_path, "line": ev.line_start, "symbol": ev.symbol_name})
            elif kw == "ml_inference" and ({"scikit-learn", "torch", "tensorflow", "transformers", "ollama"} & set(used_imports)):
                supported_parts.append("ml_inference (ML library imported)")
            elif kw == "docker" and has_docker:
                supported_parts.append("docker")
            elif kw == "ci" and has_ci:
                supported_parts.append("ci_workflow")
            elif kw == "unit_tests" and non_ci_tests:
                supported_parts.append(f"unit_tests ({len(non_ci_tests)} test files)")
                refs.append({"file": non_ci_tests[0].file_rel_path, "line": 1})
            elif kw in test_frameworks:
                supported_parts.append(kw)
            elif kw in declared_names:
                missing_parts.append(f"{kw} (listed in manifest only; no code import detected)")
            elif kw in {"postgresql", "mongodb", "redis"} and databases_seen:
                contradictions.append(
                    f"Claims {kw}, but code evidence only shows {', '.join(sorted(databases_seen))}"
                )
            else:
                missing_parts.append(kw)

        # Deduplicate refs cleanly
        dedup_refs: list[dict[str, Any]] = []
        seen_refs: set[tuple[str, Any]] = set()
        for r in refs:
            key = (str(r.get("file")), r.get("line"))
            if key not in seen_refs:
                seen_refs.add(key)
                dedup_refs.append(r)

        if contradictions:
            status = "potentially_inconsistent"
            conf = "medium"
            summary = "; ".join(contradictions)
        elif is_perf and not supported_parts:
            status = "requires_manual_review"
            conf = "low"
            summary = "Performance/accuracy metric claimed without automated benchmark verification."
        elif is_perf and supported_parts:
            status = "partially_supported"
            conf = "medium"
            summary = (
                f"Implementation detected ({', '.join(supported_parts)}), but claimed benchmark/real-time metrics "
                "require manual benchmark review."
            )
        elif supported_parts and not missing_parts:
            status = "supported_by_code"
            conf = "high" if dedup_refs else "medium"
            summary = f"Verified static evidence for: {', '.join(supported_parts)}."
        elif supported_parts and missing_parts:
            status = "partially_supported"
            conf = "medium"
            summary = (
                f"Found evidence for {', '.join(supported_parts)}; missing code proof for {', '.join(missing_parts)}."
            )
        else:
            status = "no_evidence_found"
            conf = "medium"
            summary = f"No code/manifest evidence found for claimed items: {', '.join(missing_parts)}."

        claims.append(
            ReadmeClaimDraft(
                claim_type=claim_type,
                section_name=current_section,
                claim_text=cleaned[:400],
                extracted_keywords=matched_keywords,
                verification_status=status,
                confidence=conf,
                evidence_summary=summary,
                evidence_refs=dedup_refs[:6],
            )
        )
        if len(claims) >= 40:
            break

    return claims
