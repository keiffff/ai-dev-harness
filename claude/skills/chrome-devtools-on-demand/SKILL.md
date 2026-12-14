---
name: chrome-devtools-on-demand
description: Inspect Chrome network, console and performance or reproduce bandwidth, latency and recovery using isolated Chrome DevTools.
---

# chrome-devtools-on-demand

Apply the diagnostic and isolation rules from `chrome-devtools-on-demand/SKILL.md` in the shared skills directory. Use the registered Claude `chrome-devtools` MCP with its configured isolated profile and usage statistics disabled. Search for its existing tools in the current session; the Codex registration script belongs to Codex. An explicit request for the external browser and the latest user's standalone `browser-control: allow` are required to use it. For network emulation keep the target page explicit, collect the requested observations, then reset emulation and close only the investigation's own pages. Ordinary Orca embedded browser operations use the parent workflow and project login procedure.
