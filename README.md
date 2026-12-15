# Lutz

A personal workspace that runs on your computer. Study a subject, track a collection, check a wallet or search a company’s job board. Keep the sections you use. Switch the rest off.

I built Lutz because I wanted to change AI assistants without starting over. My records live in SQLite, my notes are Markdown, and the assistant reads the parts I choose through the [Model Context Protocol](docs/mcp.md). The dashboard works on its own.

![Lutz running the demo. A music theory question sits beside a dial showing three cards due.](docs/desk.png)

## Try it

Use Python 3.11 or newer with [venv support](docs/guide.md#if-something-looks-wrong). From a macOS or Linux terminal with Git and Python installed, run the following.

```sh
git clone https://github.com/Zyori/lutz-core.git
cd lutz-core
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
lutz serve --demo
```

Open [127.0.0.1:8765](http://127.0.0.1:8765). No account, API key or model is needed. After installation, the demo can start offline.

**Try this first.** Open Collection, find the record on the watchlist and choose **Mark acquired**. Enter a price, save it, then reload. The record moves into your inventory once, even if the request is retried. Choose **Customize** to hide Collection. Turn it back on and the record is still there.

Press Ctrl+C and run `lutz serve` to start your own empty workspace. The demo stays in a separate directory.

## What’s inside

| Section | What you can do | What leaves your computer |
| --- | --- | --- |
| Study | Make flashcards for any subject. Get a hint, answer and see when the card returns. | Nothing during practice |
| Collection | Create groups, log costs, update estimates and turn watchlist entries into purchases. | Nothing during tracking |
| Wallets | Track native ETH on Ethereum and Base, and SOL on Solana, by public address. | Refresh sends the address to a network provider |
| Jobs | Search a Greenhouse or Ashby board by title and location. | The provider gets the board name. Filters run locally. |

An optional MCP client can read enabled records. Its own data handling applies to anything you share with it. The server has no tool to submit applications, sign transactions or change your records.

## Where to go next

- [Use and customize Lutz](docs/guide.md) covers storage, providers, backups and troubleshooting.
- [Connect an assistant](docs/mcp.md) includes a working configuration, tool inputs and a memory exercise.
- [Follow a request through the code](docs/architecture.md) explains the design, tests and where to extend it.

## Why this repository exists

This is the shared code behind my daily workspace. My personal installation pins a tested commit from this repository. Its curriculum, specialist pricing rules, employer preferences and data stay separate. Changes to the shared engine land here, and a standalone installation needs no access to my setup.

**Source availability** · The source is public for inspection. No open-source license has been granted.
