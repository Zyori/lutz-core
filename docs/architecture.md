# How Lutz works

[Overview](../README.md) · [Workspace guide](guide.md) · [MCP tools](mcp.md)

A browser and an AI client can open the same workspace independently. Each process opens the same SQLite file. Neither needs the other process running.

```text
Browser ── HTTP ── app.py ──────────────┐
                                        ├── Workspace ── domain modules ── SQLite
MCP client ── stdio ── protocol + tools ┘        └────── context ───────── Markdown
```

## Follow an Engineering standard

The [dashboard](../src/lutz_core/web/desk.js) offers three example answers for each section. Saving joins the questions and answers into Markdown. The [workspace](../src/lutz_core/workspace.py) checks the section and derives the filename. The [standard writer](../src/lutz_core/standards.py) checks the revision under the workspace write lock, then replaces the file atomically. A stale tab cannot silently replace a newer dashboard edit. External editors do not take that lock.

On each `lutz_context` request, the [loader](../src/lutz_core/context.py) reads `LUTZ.md`, the selected standard if present, then shared and section notes. The first two take priority within the 48,000-byte source budget. Optional notes that do not fit appear in `omitted`. Approved lessons and prior recommendations are returned separately. The package does not run a model or require embeddings.

## Trace a watchlist purchase

Start in [desk.js](../src/lutz_core/web/desk.js). The **Mark acquired** form sends a watch ID and a price. It never sends an entire inventory record.

1. [app.py](../src/lutz_core/app.py) checks the loopback host, browser origin, request token and payload size.
2. [Workspace.change](../src/lutz_core/workspace.py) checks that Collection is enabled. It forwards only the fields needed to record the purchase.
3. [CollectionStore.acquire_watchlist_item](../src/lutz_core/collection.py) begins an immediate transaction. It reads the saved watch, creates the inventory record and links the two rows. If a previous request already linked them, the caller gets that same item.
4. A failed link rolls back the item creation. A successful request commits both changes. The next dashboard request and the next MCP read see the committed records.

[The collection tests](../tests/test_collection.py) interrupt the transaction and then retry concurrently. They assert that the purchase produces exactly one inventory record. Costs and estimates use integer cents in SQLite and decimal strings at the boundary.

An item or watchlist edit includes its ID, group and title. Omitted optional fields retain their stored values inside the same transaction. An empty list clears tags or sources. An empty string clears text. Omitting an estimate keeps its source and observation date unless changes to the lot require new pricing. Passing `est_value_dollars=None` on an edit clears the current estimate, source and date while preserving valuation history.

## Read the rest by question

| Question | Code |
| --- | --- |
| What changes when a section is hidden? | [Workspace.enabled and require](../src/lutz_core/workspace.py), [tool discovery](../src/lutz_core/tools.py) |
| How does a card become due? | [Study journal and scheduler](../src/lutz_core/study.py) |
| Can a stale suggestion be approved? | [Review decisions and evidence IDs](../src/lutz_core/review.py) |
| What goes to the assistant? | [Context selection](../src/lutz_core/context.py), [MCP transport](../src/lutz_core/protocol.py) |
| How are provider calls bounded? | [Wallet cache and cooldowns](../src/lutz_core/wallets.py), [RPC transport](../src/lutz_core/rpc.py) |
| How do employer listings become leads? | [Public feed readers and snapshot logic](../src/lutz_core/jobs.py) use [bounded HTTP reads](../src/lutz_core/transport.py) without redirects, skip invalid postings and retain valid locations |
| Where do tables come from? | [Database](../src/lutz_core/db.py), [SQL migrations](../src/lutz_core/migrations) |

## Preserve a recommendation

A local integration can use [recommendations.record](../src/lutz_core/recommendations.py) to preserve a call it expects to revisit. With an existing `Workspace` named `workspace`, a study application could do this.

```python
from lutz_core.recommendations import record

call = dict(section="study", subject="listening", stance="Repeat the exercise",
            confidence="medium", evidence="Two missed intervals", counter_case="Audio cut out",
            reconsider_if="A clean attempt with working audio")
first = record(workspace.db, **call)
record(workspace.db, **{**call, "stance": "Move on", "evidence": "All intervals correct on replay"},
       previous_id=first["id"], change_kind="evidence", change_reason="The clean attempt passed")
```

Use stable subjects. Revisions reference the current ID and explain new `evidence`, a `correction` or a changed `objective`. The transaction returns an identical retry and rejects stale edits. An objective revision must preserve the prior evidence. It checks the structure of the explanation. It cannot verify the claim. See the [concurrency and context tests](../tests/test_recommendations.py).

## How the personal installation fits

The package contains the reusable parts of a larger personal system. A separate application consumes the same modules at a pinned Git revision. It supplies its own data directory, migration history and policies. This distinction matters in three places.

- **Study** shares the journal and progress calculations. A custom course can supply its own exercises through `submit_session`. The standalone dashboard uses short flashcards.
- **Collection** shares inventory, valuations and the purchase transaction. A specialized catalog can attach its own pricing logic without changing the purchase flow.
- **Jobs** shares the feed readers. An application with a scheduler can call `scan` with a board map, a matching function and a local clock. The included dashboard uses one manual lookup at a time.

The dependency flows from this repository to the personal installation. Public commits contain the package, examples and tests. No export or sanitization of a live database is part of the build.

## Make a change

From an activated virtual environment in the repository root, install an editable copy and run the tests.

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

The tests use disposable databases and simulated provider responses. The HTTP test opens a temporary loopback socket. No credentials are needed. To check packaging, install with `python -m pip install .` in a fresh virtual environment and run the same tests. This exercises the installed SQL files and browser assets.

When changing a storage rule, start with a failing test against a temporary database. Add a new SQL file for schema changes. The database applies files in filename order and remembers each applied filename. Editing an existing file cannot upgrade a workspace that already applied it.

To change a teaching suggestion, read `study_rule` in [workspace.py](../src/lutz_core/workspace.py). It returns evidence, a reason the evidence could be misleading, a proposed lesson and the IDs behind it. Add a case to [test_workspace.py](../tests/test_workspace.py) that proves the note stays out of context until accepted.

For a release, update [`__version__`](../src/lutz_core/__init__.py) and summarize what changed in the [changelog](../CHANGELOG.md). The Python package and MCP server use the same version.
