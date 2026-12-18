"""Stage a reviewed, self-contained Wasm plugin. Never build the submitter's code."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
EDITOR = Path(os.environ.get("PHISTUDIO_EDITOR", ROOT / "_editor")).resolve()
CATALOG = ROOT / "catalog"
INDEX = CATALOG / "index.json"
MODULES = CATALOG / "modules"
EDITOR_REPO = "BigCamper68/PhiStudio-Rust"
LINTER = "phistudio.chart-linter"
CATEGORIES = ("Analysis", "Generation", "Maintenance", "Other")
MAX_MODULE = 16 * 1024 * 1024
MAX_INDEX = 4 * 1024 * 1024
MAX_README = 64 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def source(repo, revision, directory):
    parts = repo.split("/")
    if directory:
        parts += directory.split("/")
    require(len(repo.split("/")) == 2 and all(
        re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", p) and p not in (".", "..") for p in parts
    ), "Expected owner/repository and a relative package directory")
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Pin a full lowercase commit SHA")
    return f"https://raw.githubusercontent.com/{repo}/{revision}/" + (directory + "/" if directory else "")


def fetch(base, name, limit):
    with urllib.request.build_opener(NoRedirect).open(base + name, timeout=30) as response:
        require(response.status == 200, "Expected HTTP 200")
        data = response.read(limit + 1)
    require(0 < len(data) <= limit, f"Invalid size for {name}")
    return data


def check_item(item, module):
    source(item["repository"], item["revision"], item["directory"])
    require(item["category"] in CATEGORIES, "Unknown category")
    require(item["readme"].strip() and len(item["readme"].encode()) <= MAX_README, "Invalid README")
    require(0 < len(module) <= MAX_MODULE, "Invalid module size")
    require(hashlib.sha256(module).hexdigest() == item["sha256"], "Module digest mismatch")
    manifest = item["manifest"]
    require(manifest["backend"] == {"kind": "wasm", "entry": "plugin.wasm"}, "Expected plugin.wasm")
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp)
        (package / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (package / "plugin.wasm").write_bytes(module)
        subprocess.run(["cargo", "run", "--quiet", "--locked", "-p", "phistudio-plugins",
                        "--bin", "phistudio-plugin", "--", "validate", tmp], cwd=EDITOR, check=True)


def official_ids():
    tools = json.loads((EDITOR / "assets/plugin-catalog/index.json").read_bytes())
    return {entry["manifest"]["id"] for entry in tools} | {LINTER}


def package_dir(key):
    return "plugins/chart-linter" if key == LINTER else "plugins/studio-tools"


def check(plugins, official, pending=None):
    ids = set()
    pending_hash = hashlib.sha256(pending).hexdigest() if pending is not None else None
    for item in plugins:
        key = item["manifest"]["id"]
        require(key not in ids, f"Duplicate ID: {key}")
        if key in official:
            require(item["repository"] == EDITOR_REPO and item["directory"] == package_dir(key),
                    "Reserved PhiStudio package ID")
        ids.add(key)
        digest = item["sha256"]
        require(re.fullmatch(r"[0-9a-f]{64}", digest), "Invalid SHA-256")
        path = MODULES / (digest + ".wasm")
        require(not path.is_symlink(), "Invalid module path")
        module = pending if digest == pending_hash else path.read_bytes()
        check_item(item, module)


def precedence(version):
    """SemVer precedence, ignoring build metadata. The host checks full syntax."""
    core, separator, pre = version.split("+", 1)[0].partition("-")
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", core), "Invalid version")
    identifiers = tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre.split("."))
    return tuple(map(int, core.split("."))), not separator, identifiers


def studio_package(key, revision):
    base = source(EDITOR_REPO, revision, "")
    if key == LINTER:
        manifest = json.loads(fetch(base, "plugins/chart-linter/manifest.json", 1024 * 1024))
        category, binary = "Maintenance", "linter"
    else:
        entries = json.loads(fetch(base, "assets/plugin-catalog/index.json", MAX_INDEX))
        entry = next((p for p in entries if p["manifest"]["id"] == key), None)
        require(entry, "Tool not found in reviewed revision")
        manifest, category, binary = entry["manifest"], entry["category"], "tools"
    module = fetch(base, f"assets/plugin-catalog/{binary}.wasm", MAX_MODULE)
    return manifest, category, module


def stage(args, plugins, official):
    repo = args.repository.strip().removeprefix("https://github.com/").rstrip("/").removesuffix(".git")
    revision = args.revision.strip().lower()
    directory = args.directory.strip().strip("/")
    if args.id in official:
        require(repo.lower() == EDITOR_REPO.lower(), "Reserved PhiStudio package ID")
        require(not args.mirror, "Use the reviewed editor build for official packages")
        repo, directory = EDITOR_REPO, package_dir(args.id)
    base = source(repo, revision, directory)
    if args.id in official:
        manifest, category, module = studio_package(args.id, revision)
    else:
        manifest = json.loads(fetch(base, "manifest.json", 1024 * 1024))
        category, module = args.category, None
    key = manifest["id"]
    require(key == args.id, "The submitted manifest does not match the reviewed plugin ID")
    old = next((p for p in plugins if p["manifest"]["id"] == key), None)
    if args.command == "publish":
        require(not old, "Already published. Use update")
    else:
        require(old, "No such plugin. Use publish")
        require(old["repository"].lower() == repo.lower(), "Plugin ID belongs to another repository")
    readme = fetch(base, "README.md", MAX_README).decode("utf-8-sig")
    if args.mirror:
        require(re.fullmatch(r"[0-9a-f]{64}", args.mirror), "Invalid reviewed module SHA-256")
        path = MODULES / (args.mirror + ".wasm")
        require(path.is_file() and not path.is_symlink(), "Reviewed module missing from mirror")
        module = path.read_bytes()
        require(hashlib.sha256(module).hexdigest() == args.mirror, "Reviewed module mismatch")
    elif module is None:
        module = fetch(base, "plugin.wasm", MAX_MODULE)
    digest = hashlib.sha256(module).hexdigest()
    if old:
        unchanged = old["manifest"] == manifest and old["sha256"] == digest
        require(unchanged or precedence(manifest["version"]) > precedence(old["manifest"]["version"]),
                "Changed packages require a higher plugin version")
        plugins.remove(old)
    plugins.append(dict(repository=repo, revision=revision, directory=directory,
                        category=category, sha256=digest, manifest=manifest, readme=readme))
    plugins.sort(key=lambda p: p["manifest"]["id"])
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "publish", "update", "hide", "restore", "remove"])
    parser.add_argument("--id", default="")
    parser.add_argument("--repository", default="")
    parser.add_argument("--revision", default="")
    parser.add_argument("--directory", default="")
    parser.add_argument("--category", choices=CATEGORIES, default="Other")
    parser.add_argument("--mirror", default="", help="SHA-256 of a reviewed rebuild already in the mirror")
    args = parser.parse_args()
    official = official_ids()
    hidden_path = INDEX.with_name("hidden.json")
    require(INDEX.stat().st_size <= MAX_INDEX, "Catalog exceeds 4 MiB")
    index = json.loads(INDEX.read_bytes())
    require(index["format"] == 1, "Unsupported index format")
    # Older editors ship these IDs and reject collisions in the community list.
    for group in ("plugins", "official"):
        require(all((p["manifest"]["id"] in official) == (group == "official")
                    for p in index.get(group, [])), "Wrong catalog section")
    plugins = index["plugins"] + index.get("official", [])
    hidden = json.loads(hidden_path.read_bytes()) if hidden_path.exists() else []
    previous = {p["sha256"] for p in plugins + hidden}
    require(all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in previous), "Invalid prior digest")
    module = None
    if args.command != "check":
        require(re.fullmatch(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*", args.id), "Invalid plugin ID")
    archived = any(p["manifest"]["id"] == args.id for p in hidden)
    current, other = (hidden, plugins) if archived else (plugins, hidden)
    if args.command in ("remove", "hide", "restore"):
        entry = next((p for p in current if p["manifest"]["id"] == args.id), None)
        require(entry, "No such plugin")
        if args.command != "remove":
            require(archived == (args.command == "restore"), "Plugin already has this visibility")
            other.append(entry)
        current.remove(entry)
    elif args.command in ("publish", "update"):
        module = stage(args, current, official)

    require(len(plugins) <= 256, "Too many visible entries")
    check(plugins + hidden, official, module)
    if args.command != "check":
        plugins.sort(key=lambda p: p["manifest"]["id"])
        hidden.sort(key=lambda p: p["manifest"]["id"])
        index = {"format": 1, "plugins": [], "official": []}
        for entry in plugins:
            group = "official" if entry["manifest"]["id"] in official else "plugins"
            index[group].append(entry)
        raw = (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode()
        require(len(raw) <= MAX_INDEX, "Catalog exceeds 4 MiB")
        if module is not None:
            MODULES.mkdir(exist_ok=True)
            digest = hashlib.sha256(module).hexdigest()
            (MODULES / (digest + ".wasm")).write_bytes(module)
        INDEX.write_bytes(raw)
        hidden_path.write_text(json.dumps(hidden, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for digest in previous - {p["sha256"] for p in plugins + hidden}:
            (MODULES / (digest + ".wasm")).unlink(missing_ok=True)
    print(f"Validated {len(plugins)} visible and {len(hidden)} hidden entries")


if __name__ == "__main__":
    main()
