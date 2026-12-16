# Using Lutz

[Start here](../README.md) · [Connect an assistant](mcp.md) · [Read the code](architecture.md)

## Choose your workspace

| Command | Location | Starting content |
| --- | --- | --- |
| `lutz serve` | `~/.lutz/` | Empty |
| `lutz serve --demo` | `~/.lutz/demo/` | Three music cards, a record and a watchlist entry |
| `lutz serve --home ~/practice` | `~/practice/` | Empty on first launch |

The demo persists between launches. Give it a fresh parent directory with `--home` for a new run. Use **Customize** to show or hide any section. The switch also controls access through the local MCP server. Turning off a section never erases its records.

Lutz serves a single user on the loopback interface. Other programs or accounts on the same machine may be able to open the dashboard. Use it on a trusted computer. Keep it off shared networks and public reverse proxies.

## Set a standard

A standard tells an assistant how to approach work in one section. Open **Standards**, choose a section and edit the three suggested answers. The examples stay in the browser until you choose **Save standard**. After that, edit the document directly in the dashboard or any text editor.

| Starter | Questions to settle | Example of a useful edit |
| --- | --- | --- |
| Engineering | How should work begin? Which changes need permission? What counts as done? | “For a bug fix, reproduce the failure, run `pytest tests/api` and include the result.” |
| Design | Who uses the screen? What should stand out? How should it be tested? | “A returning customer should be able to reorder with one hand. Try it at phone width.” |

Keep rules specific enough to check. If a response misses the mark, revise the line that would have changed it. [Ask an assistant to read the standard again](mcp.md#check-a-standard). For a task that spans two sections, ask for both.

### Where things belong

| File in the workspace | What belongs there |
| --- | --- |
| `LUTZ.md` | Instructions for every section |
| `standards/engineering.md`, `standards/design.md` and other section files | How to do that kind of work |
| `memory/profile.md` and `memory/decisions.md` | Background shared across sections |
| `memory/engineering.md` or another section note | Current project details and reminders |
| `workspace.sqlite` | Records, review decisions and recommendation history |

For example, keep “Run the import tests before merging” in the standard and “The new importer is under review” in the project note. Keep secrets out of all files shared with assistants.

Each standard is a plain UTF-8 Markdown file up to 12,000 bytes. To reuse a demo standard, copy its contents into the corresponding file under `~/.lutz/standards/`, creating the folder if needed. Check for existing work first. Reload the dashboard after editing files elsewhere. To stop sharing a section, turn it off in **Customize**. To start over, move its file out of the standards folder and reload.

## Study a subject

Open **Add a card**. For a French vocabulary deck, try the topic “French”, question “Bread”, answer “pain” and hint “A bakery sells it.”

An answer is a short piece of text. Capitalization and surrounding spaces do not matter. A synonym can still count as a miss. Correct answers return in 14 days, misses in one day. Dates roll over at midnight UTC. A due review takes priority over a new card.

A topic and question identify one card. Repeating an identical submission is safe. To ask a different question, add a new card. The dashboard does not yet edit or delete cards.

If you miss two distinct cards within seven days, Lutz offers a coaching suggestion. You can inspect the evidence, dismiss it, remember it or later forget it. [Try the complete exercise](mcp.md#see-how-memory-works).

## Build a collection

1. Create a group such as “Records” or “First editions”.
2. Choose **Add item** for something you own or **Watch an item** for a possible purchase.
3. Record the cost and estimated value in dollars. Leave an unknown amount blank. Entering zero means the amount is known to be zero.
4. When you buy a watched item, use **Mark acquired** and enter what you paid. This records a purchase locally. It never orders anything.
5. Use **Update estimate** when you have a new valuation. Earlier estimates stay in SQLite.

Estimates are manual. The dashboard shows up to 500 inventory entries and 200 active watches. The database retains older entries.

## Check a balance

Choose a network and paste a **public address**. Never paste a seed phrase or a private key. Add a label if useful. Saving the address stays local. **Refresh** checks the network identity and requests a native balance. The provider sees the request and your IP address.

| Network | Default endpoint | Override before starting Lutz |
| --- | --- | --- |
| Ethereum | `https://ethereum-rpc.publicnode.com` | `LUTZ_ETHEREUM_RPC_URL` |
| Base | `https://base-rpc.publicnode.com` | `LUTZ_BASE_RPC_URL` |
| Solana | `https://api.mainnet-beta.solana.com` | `LUTZ_SOLANA_RPC_URL` |

Use an HTTPS endpoint on the standard port. Keep any credentials outside the repository. A successful reading is cached for two minutes. Provider errors keep the previous balance and observation time. Check the timestamp before relying on a reading. Token balances, fiat prices and tax calculations are outside this view.

## Find jobs

Use a board identifier from the employer’s careers page. For example, enter `riotgames` for a Greenhouse board or `ashby/openai` for Ashby. Try “engineer” in the title field and leave the location blank. Board names and openings can change.

Search downloads one employer’s public listings, matches text locally and displays up to 50 results. Opening a listing takes you to the employer. Verify location, eligibility and availability there. Searches last only for the current page session. The standalone app has no scheduled search or resume upload.

## Back up and restore

Stop the server and any connected MCP processes. Copy the entire workspace directory, including `workspace.sqlite`, any SQLite sidecar files, `LUTZ.md`, `standards/` and `memory/`, to a protected backup location. Data is stored as ordinary files without application-level encryption.

To check a backup, copy it to a separate folder and open the copy with `lutz serve --home /path/to/copy`. Keep the original untouched until you have checked the records. Before upgrading, take a backup, pull the new version and run `python -m pip install --upgrade .` inside the virtual environment.

## If something looks wrong

- **Virtual environment fails with “ensurepip is not available”** — On Debian or Ubuntu, install the matching `python3-venv` package and repeat the setup. With uv, use a fresh directory such as `uv venv --seed .trial`, then `source .trial/bin/activate` and continue at `python -m pip install .`.
- **Command not found** — From the repository root, run `source .venv/bin/activate`. You can also use `python -m lutz_core serve`.
- **Port in use** — Run `lutz serve --port 8877` and use the address printed by the server.
- **Dashboard asks to reconnect** — Reload the exact printed address. Each restart creates a new request token.
- **Empty workspace** — Check the home directory, demo flag and section switches. The assistant and browser need the same workspace settings.
