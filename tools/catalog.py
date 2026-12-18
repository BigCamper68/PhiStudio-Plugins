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


def check(index, pending=None):
    require(index["format"] == 1 and len(index["plugins"]) <= 256, "Invalid catalog")
    ids = {e["manifest"]["id"] for e in json.loads((EDITOR / "assets/plugin-catalog/index.json").read_bytes())}
    ids.add(json.loads((EDITOR / "plugins/chart-linter/manifest.json").read_bytes())["id"])
    pending_hash = hashlib.sha256(pending).hexdigest() if pending is not None else None
    for item in index["plugins"]:
        key = item["manifest"]["id"]
        require(key not in ids, f"Duplicate or bundled ID: {key}")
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


def stage(args, plugins):
    repo = args.repository.strip().removeprefix("https://github.com/").rstrip("/").removesuffix(".git")
    revision = args.revision.strip().lower()
    directory = args.directory.strip().strip("/")
    base = source(repo, revision, directory)
    manifest = json.loads(fetch(base, "manifest.json", 1024 * 1024))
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
    else:
        module = fetch(base, "plugin.wasm", MAX_MODULE)
    digest = hashlib.sha256(module).hexdigest()
    if old:
        unchanged = old["manifest"] == manifest and old["sha256"] == digest
        require(unchanged or precedence(manifest["version"]) > precedence(old["manifest"]["version"]),
                "Changed packages require a higher plugin version")
        plugins.remove(old)
    plugins.append(dict(repository=repo, revision=revision, directory=directory,
                        category=args.category, sha256=digest, manifest=manifest, readme=readme))
    plugins.sort(key=lambda p: p["manifest"]["id"])
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "publish", "update", "remove"])
    parser.add_argument("--id", default="")
    parser.add_argument("--repository", default="")
    parser.add_argument("--revision", default="")
    parser.add_argument("--directory", default="")
    parser.add_argument("--category", choices=CATEGORIES, default="Other")
    parser.add_argument("--mirror", default="", help="SHA-256 of a reviewed rebuild already in the mirror")
    args = parser.parse_args()
    require(INDEX.stat().st_size <= MAX_INDEX, "Catalog exceeds 4 MiB")
    index = json.loads(INDEX.read_bytes())
    plugins = index["plugins"]
    previous = {p["sha256"] for p in plugins}
    require(all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in previous), "Invalid prior digest")
    module = None
    if args.command != "check":
        require(re.fullmatch(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*", args.id), "Invalid plugin ID")
    if args.command == "remove":
        index["plugins"] = [p for p in plugins if p["manifest"]["id"] != args.id]
        require(len(index["plugins"]) < len(plugins), "No such plugin")
    elif args.command in ("publish", "update"):
        module = stage(args, plugins)
    check(index, module)
    if args.command != "check":
        raw = (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode()
        require(len(raw) <= MAX_INDEX, "Catalog exceeds 4 MiB")
        if module is not None:
            MODULES.mkdir(exist_ok=True)
            digest = hashlib.sha256(module).hexdigest()
            (MODULES / (digest + ".wasm")).write_bytes(module)
        INDEX.write_bytes(raw)
        for digest in previous - {p["sha256"] for p in index["plugins"]}:
            (MODULES / (digest + ".wasm")).unlink(missing_ok=True)
    print(f"Validated {len(index['plugins'])} community entries")


if __name__ == "__main__":
    main()
