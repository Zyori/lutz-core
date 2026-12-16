# Lutz Core

Lutz Core keeps working preferences, records and decisions on your computer so you can switch AI assistants without starting over. The dashboard works on its own. An assistant can read the same workspace through the [Model Context Protocol (MCP)](docs/mcp.md).

## How memory works

- **Selective context.** Ask about engineering and Lutz loads shared instructions, the Engineering standard and relevant notes. Design and Study stay out of that request. [See how files are selected](src/lutz_core/context.py).
- **Durable records.** Markdown describes how to work. SQLite records what happened, from a purchase price to a missed exercise. Both survive a new chat or a change of model. [Explore the records](src/lutz_core/migrations).
- **Decision history.** Applications can save advice with its evidence, the strongest objection and what would change the recommendation. A revision must explain why it changed. A later assistant can compare the original and latest recommendations. [See the Python example](docs/architecture.md#preserve-a-recommendation).
- **Learning with approval.** Miss two different flashcards within seven days and Study suggests starting with a worked example. It shows the evidence and points out that a typo could explain a miss. Only **Remember** adds the lesson to future Study requests. **Forget** removes it. [Try the exercise](docs/mcp.md#see-how-memory-works).

## Try it

Use Git and Python 3.11 or newer with [venv support](docs/guide.md#if-something-looks-wrong) on macOS or Linux.

```sh
git clone https://github.com/Zyori/lutz-core.git
cd lutz-core
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
lutz serve --demo
```

Open [127.0.0.1:8765](http://127.0.0.1:8765). The demo runs offline after installation. No account, API key or model is required.

1. Open **Standards → Engineering**. Change one answer, such as which test command should run before a change is complete. Choose **Save standard**.
2. [Connect an assistant](docs/mcp.md#connect-the-demo-first) and ask “What does the Engineering standard say about testing?” Switch assistants or start a new chat and ask again using the same workspace.
3. Edit the standard whenever the answer stops fitting the project. The next context request reads the updated file.

![The Engineering starter in the demo dashboard, with three editable answers.](docs/desk.png)

Press Ctrl+C and run `lutz serve` to start a separate, empty workspace. To keep a standard from the demo, follow the [workspace guide](docs/guide.md#set-a-standard).

## What comes with the workspace

**Standards** has a starter for every section. Engineering and Design provide guidance for assistants. Four sections also have interactive tools.

| Section | Dashboard | External requests |
| --- | --- | --- |
| Study | Practice flashcards and review coaching suggestions | None |
| Collection | Track inventory, estimates and watchlist purchases | None |
| Wallets | Check native ETH on Ethereum and Base, or SOL on Solana | Refresh sends a public address to the network provider |
| Jobs | Search a Greenhouse or Ashby board | The provider gets the board name. Filters run locally. |

Use **Customize** to hide a section and block its MCP tools without erasing the data. Connected clients may send results to their model providers. The included MCP server is read-only.

## Build on Core

The [Python package](docs/architecture.md) supplies the context loader, storage, review rules and tools behind the dashboard. A separate application can use those modules with its own standards, integrations and scheduled work. The standalone workspace runs locally for one person.

[Workspace guide](docs/guide.md) · [MCP setup](docs/mcp.md) · [Architecture and tests](docs/architecture.md)

**Source availability** · The source is public for inspection. No open-source license has been granted.
