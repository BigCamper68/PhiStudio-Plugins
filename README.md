# PhiStudio Plugins

In [PhiStudio Rust](https://github.com/BigCamper68/PhiStudio-Rust), open **Projects → Plugins → Catalog**.
Select a plugin to read its description, then choose **Install plugin**.
Open **Installed** to review permissions and enable it. Use **Refresh** in the catalog to check for updates.

## Submit a plugin

1. Publish your source, build instructions and redistribution license in a public GitHub repository.
2. Put `manifest.json`, `README.md` and a self-contained `plugin.wasm` in the same directory. The editor uses the README as your plugin description. Explain how to use the plugin and why it needs each permission. Keep the README within 64 KiB and the Wasm module within 16 MiB.
3. [Submit a plugin or update](https://github.com/BigCamper68/PhiStudio-Plugins/issues/new?template=plugin.yml) with the full commit SHA. For updates, keep the same repository and plugin ID. Increase the plugin version when changing the module or manifest.

[SDK guide](https://github.com/BigCamper68/PhiStudio-Rust/blob/main/docs/PLUGINS.md) · [Example plugin](https://github.com/BigCamper68/PhiStudio-Rust/tree/main/examples/plugins/note-statistics)
