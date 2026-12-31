# NX-Agent-Kit

## [V2 public preview 2 · 07.54](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-preview.2)

[Download the Windows bundle](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-preview.2/NXAK-07.54-V2.zip) · [SHA-256 checksums](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-preview.2/SHA256SUMS.txt) · [Report an issue](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues)

Connect a local AI agent to Siemens NX (UG) through MCP. V2 includes an independent core, an optional plugin host and background modeling. Tests on NX 1872.1500 and Designcenter 2612.1700 covered creating a block, saving and reopening a PRT, exporting STEP and measuring a sample part.

1. Install external Python 3.12 with the Windows py launcher and Tcl/Tk. Extract the entire ZIP into a writable folder.
2. Open `v2/Start-V2.cmd` and select **2** to set up dependencies. Internet access or a local package source is required.
3. Reopen the menu, choose **6** and select **一键预览四件套** to preview four examples without NX. Creating actual parts requires a licensed local NX installation.

Use a separate client profile and disposable test parts. Production use and full V1 compatibility have not been validated. The optional Siemens MCP connection and tool discovery were verified, data retrieval is pending. Keep your existing V1 installation.

[中文](README.md) · [English](README.en.md) · [V1](https://github.com/wzsgdb-gth/NX-Agent-Kit/tree/main) · [GPL-3.0](LICENSE-GPL-3.0)
