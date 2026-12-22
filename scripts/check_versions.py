"""Verify runtime and toolchain version alignment against versions.toml."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


_REQ_PATTERN = re.compile(r"^([A-Za-z0-9._-]+)(?:\[[^\]]+\])?\s*(.*)$")


def _parse_requirements(specs: list[str]) -> dict[str, str]:
    """Map normalized PEP 503 package names to their version specifier strings."""
    parsed: dict[str, str] = {}
    for raw in specs:
        match = _REQ_PATTERN.match(raw.strip())
        if not match:
            continue
        name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
        specifier = match.group(2).strip()
        parsed[name] = specifier
    return parsed


def _check_backend(versions: dict[str, Any], errors: list[str]) -> None:
    runtime = versions["runtime"]
    backend_versions = versions["backend"]
    python_ver: str = runtime["python"]
    expected_py_tag = f"py{python_ver.replace('.', '')}"

    pyproject_path = REPO_ROOT / "backend" / "pyproject.toml"
    pyproject = _load_toml(pyproject_path)

    requires_python = pyproject.get("project", {}).get("requires-python")
    if requires_python != f">={python_ver}":
        errors.append(
            f"backend/pyproject.toml requires-python={requires_python!r}, expected '>={python_ver}'"
        )

    ruff_target = pyproject.get("tool", {}).get("ruff", {}).get("target-version")
    if ruff_target != expected_py_tag:
        errors.append(
            f"backend/pyproject.toml tool.ruff.target-version={ruff_target!r}, "
            f"expected {expected_py_tag!r}"
        )

    ty_python = pyproject.get("tool", {}).get("ty", {}).get("environment", {}).get("python-version")
    if ty_python != python_ver:
        errors.append(
            f"backend/pyproject.toml tool.ty.environment.python-version={ty_python!r}, "
            f"expected {python_ver!r}"
        )

    runtime_deps = _parse_requirements(pyproject.get("project", {}).get("dependencies", []))
    runtime_expectations: dict[str, str] = {
        "fastapi": backend_versions["fastapi"],
        "fastmcp": backend_versions["fastmcp"],
        "httpx": backend_versions["httpx"],
        "sqlalchemy": backend_versions["sqlalchemy"],
        "alembic": backend_versions["alembic"],
        "psycopg": backend_versions["psycopg"],
        "opentelemetry-api": backend_versions["opentelemetry"],
        "opentelemetry-sdk": backend_versions["opentelemetry"],
        "opentelemetry-exporter-otlp-proto-http": backend_versions["opentelemetry"],
    }
    for pkg_name, expected_spec in runtime_expectations.items():
        actual_spec = runtime_deps.get(pkg_name)
        if actual_spec != expected_spec:
            errors.append(
                f"backend/pyproject.toml project.dependencies {pkg_name}={actual_spec!r}, "
                f"expected {expected_spec!r}"
            )

    dev_deps = _parse_requirements(pyproject.get("dependency-groups", {}).get("dev", []))
    for tool_name in ("ruff", "ty"):
        expected_spec = backend_versions[tool_name]
        actual_spec = dev_deps.get(tool_name)
        if actual_spec != expected_spec:
            errors.append(
                f"backend/pyproject.toml dependency-groups.dev {tool_name}={actual_spec!r}, "
                f"expected {expected_spec!r}"
            )

    python_version_file = REPO_ROOT / "backend" / ".python-version"
    if not python_version_file.is_file():
        errors.append("backend/.python-version is missing")
    else:
        pinned_python = python_version_file.read_text(encoding="utf-8").strip()
        if pinned_python != python_ver:
            errors.append(f"backend/.python-version={pinned_python!r}, expected {python_ver!r}")


_NPM_MAJOR_PATTERN = re.compile(r"^(?:[\^~]|>=)?([0-9]+)(?:\.[0-9]+){0,2}(?:\s|$)")


def _extract_npm_major(spec: str | None) -> str | None:
    if not spec:
        return None
    match = _NPM_MAJOR_PATTERN.match(spec.strip())
    return match.group(1) if match else None


def _check_frontend(versions: dict[str, Any], errors: list[str]) -> None:
    runtime = versions["runtime"]
    frontend_versions = versions["frontend"]
    node_ver: str = runtime["node"]
    pnpm_ver: str = runtime["pnpm"]

    package_json_path = REPO_ROOT / "frontend" / "package.json"
    package_json: dict[str, Any] = json.loads(package_json_path.read_text(encoding="utf-8"))

    package_manager = str(package_json.get("packageManager", ""))
    if not (
        package_manager == f"pnpm@{pnpm_ver}" or package_manager.startswith(f"pnpm@{pnpm_ver}.")
    ):
        errors.append(
            f"frontend/package.json packageManager={package_manager!r}, "
            f"expected prefix 'pnpm@{pnpm_ver}.'"
        )

    engines_node = package_json.get("engines", {}).get("node")
    if engines_node != f">={node_ver}":
        errors.append(
            f"frontend/package.json engines.node={engines_node!r}, expected '>={node_ver}'"
        )

    deps: dict[str, str] = package_json.get("dependencies", {})
    dev_deps: dict[str, str] = package_json.get("devDependencies", {})

    dep_expectations: list[tuple[str, dict[str, str], str, str]] = [
        ("dependencies", deps, "next", frontend_versions["next"]),
        ("dependencies", deps, "react", frontend_versions["react"]),
        ("dependencies", deps, "react-dom", frontend_versions["react"]),
        ("dependencies", deps, "next-intl", frontend_versions["next_intl"]),
        ("devDependencies", dev_deps, "typescript", frontend_versions["typescript"]),
    ]
    for section, mapping, pkg_name, expected_major in dep_expectations:
        actual_spec = mapping.get(pkg_name)
        if _extract_npm_major(actual_spec) != expected_major:
            errors.append(
                f"frontend/package.json {section}.{pkg_name}={actual_spec!r}, "
                f"expected major {expected_major!r}"
            )


def _check_workflows(versions: dict[str, Any], errors: list[str]) -> None:
    workflows_dir = REPO_ROOT / ".github" / "workflows"
    if not workflows_dir.is_dir():
        return

    runtime = versions["runtime"]
    python_ver: str = runtime["python"]
    uv_ver: str = runtime["uv"]
    node_ver: str = runtime["node"]

    # Match YAML key-value pins without introducing third-party YAML parser dependencies.
    python_pattern = re.compile(r"^\s*python-version:\s*['\"]?([0-9.]+)['\"]?\s*$")
    node_pattern = re.compile(r"^\s*node-version:\s*['\"]?([0-9.]+)['\"]?\s*$")
    uv_uses_pattern = re.compile(r"uses:\s*astral-sh/setup-uv@")
    uv_version_pattern = re.compile(r"^\s*version:\s*['\"]?([0-9.]+)['\"]?\s*$")

    for workflow_path in sorted(workflows_dir.glob("*.yml")):
        lines = workflow_path.read_text(encoding="utf-8").splitlines()
        rel = workflow_path.relative_to(REPO_ROOT)
        in_setup_uv = False

        for line_no, line in enumerate(lines, start=1):
            if uv_uses_pattern.search(line):
                in_setup_uv = True
                continue
            if in_setup_uv and line.strip().startswith("- "):
                in_setup_uv = False

            py_match = python_pattern.match(line)
            if py_match and py_match.group(1) != python_ver:
                errors.append(
                    f"{rel}:{line_no} python-version={py_match.group(1)!r}, expected {python_ver!r}"
                )

            node_match = node_pattern.match(line)
            if node_match:
                found_node = node_match.group(1)
                if found_node != node_ver and not found_node.startswith(f"{node_ver}."):
                    errors.append(
                        f"{rel}:{line_no} node-version={found_node!r}, "
                        f"expected {node_ver!r} (or {node_ver}.x)"
                    )

            if in_setup_uv:
                uv_match = uv_version_pattern.match(line)
                if uv_match:
                    found_uv = uv_match.group(1)
                    if found_uv != uv_ver and not found_uv.startswith(f"{uv_ver}."):
                        errors.append(
                            f"{rel}:{line_no} setup-uv version={found_uv!r}, "
                            f"expected {uv_ver!r} (or {uv_ver}.x)"
                        )
                    in_setup_uv = False


def _check_dockerfiles(versions: dict[str, Any], errors: list[str]) -> None:
    docker = versions.get("docker", {})
    uv_ver: str | None = versions.get("runtime", {}).get("uv")
    dockerfile_expectations = [
        (REPO_ROOT / "backend" / "Dockerfile", docker.get("python_image")),
        (REPO_ROOT / "frontend" / "Dockerfile", docker.get("node_image")),
    ]
    for path, expected_image in dockerfile_expectations:
        if not path.is_file() or not expected_image:
            continue
        content = path.read_text(encoding="utf-8")
        if f"FROM {expected_image}" not in content:
            errors.append(
                f"{path.relative_to(REPO_ROOT)} does not reference base image {expected_image!r}"
            )
        if path.parent.name == "backend" and uv_ver:
            expected_uv_ref = f"ghcr.io/astral-sh/uv:{uv_ver}"
            if expected_uv_ref not in content:
                errors.append(
                    f"{path.relative_to(REPO_ROOT)} does not reference uv image {expected_uv_ref!r}"
                )


def _check_compose(versions: dict[str, Any], errors: list[str]) -> None:
    compose_path = REPO_ROOT / "compose.yaml"
    if not compose_path.is_file():
        return
    docker = versions.get("docker", {})
    content = compose_path.read_text(encoding="utf-8")

    postgres_image = docker.get("postgres_image")
    if postgres_image and f"image: {postgres_image}" not in content:
        errors.append(f"compose.yaml does not reference database image {postgres_image!r}")

    network_name = docker.get("network_name")
    if network_name and network_name not in content:
        errors.append(f"compose.yaml does not reference Docker network {network_name!r}")


def main() -> int:
    versions = _load_toml(REPO_ROOT / "versions.toml")
    errors: list[str] = []

    _check_backend(versions, errors)
    _check_frontend(versions, errors)
    _check_workflows(versions, errors)
    _check_dockerfiles(versions, errors)
    _check_compose(versions, errors)

    if errors:
        print("Version alignment check FAILED:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print("Version alignment check passed (versions.toml matches manifests and workflows).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
