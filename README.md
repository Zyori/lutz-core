# Lutz Core

**Lutz** (Logical Utilitarian Task Zombie) is a personal AI assistant created by [Zyori](https://github.com/Zyori). It keeps your working preferences, records and decisions available across chats and AI providers.

> If you switched AI models tomorrow, what would you want the next one to remember?

For a writer, it might be the edits they make to every draft. For an engineer, it might be why the team ruled out a database migration and what would justify taking another look. Lutz keeps those lessons and decisions in a workspace you control, so a new assistant can pick up where the last one left off.

## How Core powers Lutz Bot

**Lutz Core** is the public Python framework in this repository. It includes a local dashboard, a SQLite database for records and editable Markdown files for standards and notes. AI assistants can read the workspace through the [Model Context Protocol (MCP)](docs/mcp.md). The dashboard also runs on its own.

**Lutz Bot** is Zyori’s private extension of Core. It uses the same Python modules and adds personal workflows, external integrations and a background scheduler called the heartbeat.

The writing workflow shows how the two fit together. Bot compares drafts with published articles. If the published pieces consistently run shorter, Bot can suggest checking for repetition on the next editing pass. Core presents the evidence for review. The author decides whether to make that suggestion a standing preference.

The [public demo](#try-it) lets you try the same review process with flashcards, even without an AI model.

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

## Explore the implementation

The [architecture guide](docs/architecture.md) follows a standard from the browser to an assistant, traces a purchase through a SQLite transaction and shows how to [record and revise a recommendation](docs/architecture.md#preserve-a-recommendation) in Python.

[Workspace guide](docs/guide.md) · [MCP setup](docs/mcp.md) · [Run the tests](docs/architecture.md#make-a-change) · [Changelog](CHANGELOG.md)

**Source availability** · The source is public for inspection. No open-source license has been granted.
