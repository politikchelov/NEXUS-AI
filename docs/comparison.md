# Nearby open-source projects

Reviewed on 2026-12-26 using their public GitHub repository descriptions and metadata:

| Project | Focus | NEXUS difference |
|---|---|---|
| [callstack/agent-device](https://github.com/callstack/agent-device) | A device-control layer with CLI, MCP server, and Node.js API spanning mobile, web, TV, wearables, and desktop. | NEXUS is an end-user operator with a single approval dashboard and local hub, rather than a general agent integration library. It currently supports only its own Windows and Android agents. |
| [OthersideAI/self-operating-computer](https://github.com/OthersideAI/self-operating-computer) | Desktop computer-use agent built around visual input and mouse/keyboard control. | NEXUS deliberately avoids screen scraping and unrestricted GUI/shell control. Its first actions are narrower, explicit, reviewable device capabilities. |
| [Orkas-AI/Orkas](https://github.com/Orkas-AI/Orkas) | Local-first desktop AI team and workflow coordinator for Windows/macOS. | NEXUS focuses on a shared web panel and paired mobile + desktop endpoints; its Android agent is native, but its current autonomous planning and device capabilities are much smaller. |

These are useful reference points, not code dependencies. NEXUS does not copy their implementation. The best architectural fit is to keep the NEXUS hub and approval lifecycle small, then grow device adapters and model providers behind explicit interfaces. Do not claim parity with their broader automation capabilities.
