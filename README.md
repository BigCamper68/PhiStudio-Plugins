# PhiStudio Plugins

The community catalog for [PhiStudio Rust](https://github.com/BigCamper68/PhiStudio-Rust/tree/pL2).
Browse **Projects → Plugins → Catalog** in the editor. **Refresh** fetches the latest
[index](catalog/index.json). The editor displays the reviewed README and downloads
a module only when you choose to install or update it. After verification, the
plugin starts disabled. Review permissions before enabling it.

## Submit a plugin

1. Publish your source, redistribution license and reproducible build instructions in a public GitHub repository. See the [SDK guide](https://github.com/BigCamper68/PhiStudio-Rust/blob/pL2/docs/PLUGINS.md) and [example](https://github.com/BigCamper68/PhiStudio-Rust/tree/pL2/examples/plugins/note-statistics).
2. Place `manifest.json`, `README.md` and a self-contained `plugin.wasm` together at the repository root or in a subdirectory. Use a unique ID, a short summary and only the permissions you need. The module limit is 16 MiB. Native plugins and separate resources are unsupported.
3. Explain usage and permissions in the README. Use UTF-8 Markdown up to 64 KiB with absolute HTTPS links. Images and embedded HTML are unsupported.
4. [Submit a review request](https://github.com/BigCamper68/PhiStudio-Plugins/issues/new?template=plugin.yml). Include the exact 40-character commit SHA. For updates, keep the same ID and repository. Increase the plugin version when changing the module or manifest. README-only edits can keep the version and also require review.

## Moderate a submission

Check repository ownership, license, source, dependencies, README links and permission requests. Compare the module with a reproducible build and test in a disposable library. Use an isolated environment without credentials for third-party builds.

Open [Actions → Manage plugins](https://github.com/BigCamper68/PhiStudio-Plugins/actions/workflows/moderate.yml), choose **Run workflow** on **main**, then select an operation.

| Operation | Required information | Result |
| --- | --- | --- |
| `publish` | ID, repository, commit SHA, package directory if needed, category | Adds a new listing |
| `update` | Same fields with the new reviewed commit | Replaces the matching listing |
| `hide` | Plugin ID only | Moves the listing out of the editor catalog |
| `restore` | Plugin ID only | Returns the stored listing to the catalog |

Leave **Validate and show changes without publishing** checked for a preview. Look at the run summary for the changed files, version and module SHA-256. To apply, run again with the same inputs and clear that checkbox. The workflow checks the package using a pinned PhiStudio SDK and commits the snapshot to `main` as GitHub Actions with the moderator's username in the commit message. No personal token or application rebuild is needed. If another moderator publishes first, refresh and rerun against the latest commit.

Normally leave the optional mirror field blank. For a moderator-built module, first commit the reviewed binary to `catalog/modules/<lowercase-sha256>.wasm` and enter its 64-character digest there. This substitutes only the binary. The manifest and README always come from the specified upstream commit.

Hidden entries remain in [hidden.json](catalog/hidden.json) with their IDs reserved, module files and reviewed metadata intact. You can update a hidden entry without making it visible. Restoring needs no new submission. Hiding affects discovery after the next successful refresh. It leaves installed copies alone and files remain public on GitHub. GitHub may cache the old list briefly.

The live index has two sections. `plugins` contains community submissions and `official` contains the ten packages previously bundled with PhiStudio. Older editors ignore the official section and continue to show their bundled copies. For an official update, enter the ID, `BigCamper68/PhiStudio-Rust` and the reviewed editor commit. The workflow locates the release module, manifest, README and category automatically. The nine Studio Tools share a module but each ID has independent visibility and permissions.

## Maintenance

Limit write access to trusted moderators. The editor trusts this repository. A submission never triggers publication. Pull requests and pushes run [read-only validation](https://github.com/BigCamper68/PhiStudio-Plugins/actions/workflows/validate.yml). Moderation validates changes before pushing. The index is limited to 256 entries and 4 MiB.

For local checks, use Python 3.11 or newer, Rust and a checkout of the editor at the commit pinned in [the validator setup](.github/actions/editor/action.yml).

```sh
export PHISTUDIO_EDITOR=/path/to/PhiStudio-Rust
python3 -m unittest discover -s tools
python3 tools/catalog.py check
```
