# Connect an assistant

[Overview](../README.md) · [Workspace guide](guide.md) · [Architecture](architecture.md)

Lutz speaks the Model Context Protocol over standard input and output. A client starts the process. You do not need to run the browser server for this to work.

## Connect the demo first

In the virtual environment from the [quick start](../README.md#try-it), run `command -v lutz`. Use that absolute path in your MCP client’s configuration. Clients that accept a JSON server map can use the following shape.

```json
{
  "mcpServers": {
    "lutz": {
      "command": "/absolute/path/to/lutz-core/.venv/bin/lutz",
      "args": ["mcp", "--demo"]
    }
  }
}
```

Restart the client and ask “Use Lutz to list the watchlist entries and their target prices.” A fresh demo contains **Studio B · Live sessions** with a **$35** target.

To connect your actual workspace, remove `--demo`. If you used `--home`, pass the same absolute directory to both commands. Only connect clients you trust with the enabled records. The client may send results to its model provider.

## Check a standard

Save a rule in **Standards → Engineering**. Ask the client to call `lutz_context` with `{"section":"engineering"}` and quote the rule. Look for `standards/engineering.md` in the returned `notes`. Change the rule and call again. The new text replaces the old one on the next read. A request for `{"section":"design"}` leaves out the Engineering standard.

A client must request context to receive it. A standard guides the assistant but cannot enforce its behavior. A client can request any enabled section separately. Disabling a section cannot retract content already delivered.

## Available tools

| Tool | Input | Result |
| --- | --- | --- |
| `lutz_context` | `{"section":"study"}` | Shared notes, the selected standard and section notes, approved guidance and a short index of historical advice |
| `lutz_study` | `{}` | Next question and hint, review count and progress |
| `lutz_collection` | `{}` | Groups, inventory, estimates and active watches |
| `lutz_wallets` | `{}` | Public addresses, labels and cached balances |

The section names are `engineering`, `design`, `study`, `collection`, `wallets` and `jobs`. Engineering, Design and Jobs support context only. The assistant cannot initiate network lookups. A disabled section is excluded from tool discovery and rejected on access, including from an already open session. Refresh your client’s tool list if it caches the old names.

## See how memory works

1. Open **Study** in a fresh demo. Answer two different cards incorrectly. This creates a proposed coaching note.
2. Ask your client to call `lutz_context` with `{"section":"study"}`. The `approved` field is empty.
3. Choose **Remember** in the dashboard. Call the same tool again. The suggested teaching preference now appears.
4. Choose **Forget**. The note disappears from the dashboard and the next call excludes the lesson. Existing conversations in your client keep whatever they already received.

The review rule uses recorded outcomes. No background model writes or approves guidance. The review window resets weekly, and a changed proposal needs a fresh decision.

## Add your own notes

Open the workspace directory from the [guide](guide.md#choose-your-workspace). Edit `LUTZ.md` for general instructions. Put shared preferences in `memory/profile.md` and ongoing decisions in `memory/decisions.md`. Put subject-specific notes in a file like `memory/study.md`.

A good study note might be “Start with one spoken example. Wait for a translation attempt before giving a clue.” Keep credentials out of these files. Context loads up to 48,000 bytes of source text, with omitted files listed separately.

## Revisit an earlier recommendation

Applications using the Python package can record advice locally. The standalone MCP interface stays read-only. Its `recommendations` field is empty until a local application saves a call. It lists up to three recent subjects from the last week in the enabled section, including each item's `topic`. Pass `{"section":"study","query":"listening"}` to search up to five older subjects or stances, or `{"section":"study","subject":"listening"}` for the latest and original records, newest first.

Treat these records as historical claims. Verify the evidence before relying on it. Saving advice never edits notes or approves a lesson.

## Test without a client

```sh
echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | lutz mcp --demo
```

The command prints a JSON response and exits when input ends. Starting `lutz mcp` interactively waits for a message.
