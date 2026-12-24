#!/usr/bin/env python3
"""Check SV's standard GitHub source-archive distribution without installing it.

Marketplace's integration layout is custom_components/<domain> in the source
archive. This check covers that packaging contract; it does not emulate store
authentication, release selection, download or Home Assistant runtime setup.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
from zipfile import ZipFile

DOMAIN = "sv_dashboard"
ROOT = Path(__file__).resolve().parents[1]


def archive_package(archive: Path) -> tuple[dict[str, bytes], dict]:
    """Read the single SV integration while ignoring repository-only files."""
    with ZipFile(archive) as source:
        names = [name for name in source.namelist() if not name.endswith("/")]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate archive members")
        for name in names:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name:
                raise ValueError("Unsafe archive path")
            info = source.getinfo(name)
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Symlink in source archive")
        roots = {PurePosixPath(name).parts[0] for name in names}
        if len(roots) != 1:
            raise ValueError("Expected one GitHub source archive root")
        root = next(iter(roots))
        config = json.loads(source.read(f"{root}/hacs.json"))
        if config.get("content_in_root", False) or config.get("zip_release", False):
            raise ValueError("SV uses standard source archives, not root/custom-ZIP mode")
        integrations = {
            PurePosixPath(name).parts[2]
            for name in names
            if len(PurePosixPath(name).parts) > 3
            and PurePosixPath(name).parts[1] == "custom_components"
        }
        if integrations != {DOMAIN}:
            raise ValueError(f"Expected only {DOMAIN}: {sorted(integrations)}")
        prefix = f"{root}/custom_components/{DOMAIN}/"
        package = {
            name.removeprefix(prefix): source.read(name)
            for name in names if name.startswith(prefix)
        }
    required = {"__init__.py", "config_flow.py", "manifest.json", "const.py",
                "brand/icon.png", "static/frontend.js", "static/hero-bootstrap.js", "translations/en.json"}
    if missing := required - package.keys():
        raise ValueError(f"Missing package files: {sorted(missing)}")
    if any("__pycache__" in PurePosixPath(path).parts or path.endswith(".pyc")
           for path in package):
        raise ValueError("Generated Python bytecode in package")
    manifest = json.loads(package["manifest.json"])
    if manifest.get("domain") != DOMAIN or not manifest.get("config_flow"):
        raise ValueError("Wrong integration identity")
    constants = ast.parse(package["const.py"].decode())
    frontend_version = next(
        ast.literal_eval(node.value) for node in constants.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "FRONTEND_VERSION"
                for target in node.targets)
    )
    if manifest.get("version") != frontend_version:
        raise ValueError("Manifest and frontend version differ")
    return package, manifest


def check_source(root: Path) -> dict:
    """Round-trip the tracked working-tree bytes through a source ZIP."""
    paths = subprocess.check_output(
        ["git", "ls-files", "-z"], cwd=root
    ).decode().split("\0")
    paths = [path for path in paths if path]
    expected = {}
    with tempfile.TemporaryDirectory(prefix="sv-marketplace-layout-") as temporary:
        archive = Path(temporary) / "source.zip"
        with ZipFile(archive, "w") as target:
            for relative in paths:
                path = root / relative
                if path.is_symlink():
                    raise ValueError(f"Tracked symlink: {relative}")
                target.writestr(f"sv_dashboard-source/{relative}", path.read_bytes())
                prefix = f"custom_components/{DOMAIN}/"
                if relative.startswith(prefix):
                    expected[relative.removeprefix(prefix)] = path.read_bytes()
        package, manifest = archive_package(archive)
        if package != expected:
            raise ValueError("Archive package differs from tracked source bytes")
        # Also prove that a normal package extraction preserves paths and bytes.
        installed = Path(temporary) / "custom_components" / DOMAIN
        for relative, content in package.items():
            path = installed / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        if any((installed / path).read_bytes() != content for path, content in expected.items()):
            raise ValueError("Extracted package differs from source")
    digest = hashlib.sha256()
    for path, content in sorted(package.items()):
        digest.update(path.encode() + b"\0" + hashlib.sha256(content).digest())
    return {"domain": DOMAIN, "version": manifest["version"],
            "package_files": len(package), "package_digest": digest.hexdigest(),
            "distribution": "standard_github_source_archive", "result": "PASS"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--archive", type=Path,
                        help="inspect a previously downloaded GitHub source ZIP")
    args = parser.parse_args()
    if args.archive:
        package, manifest = archive_package(args.archive)
        result = {"domain": DOMAIN, "version": manifest["version"],
                  "package_files": len(package), "result": "PASS"}
    else:
        result = check_source(args.source_root.resolve(strict=True))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
