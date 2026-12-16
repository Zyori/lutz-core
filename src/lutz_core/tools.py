"""MCP is a read surface. Changes and outbound requests belong to the owner."""

from .workspace import Workspace

DESCRIPTIONS = {
    "study": "Read the next prompt, hint and study progress without the answer.",
    "collection": "Read collection groups, inventory and the watchlist.",
    "wallets": "Read public addresses and cached native balances without a network request.",
}


class Tools:
    def __init__(self, workspace: Workspace):
        self.workspace = workspace

    def definitions(self):
        enabled = self.workspace.enabled()
        tools = []
        if enabled:
            tools.append(
                {
                    "name": "lutz_context",
                    "description": (
                        "Read the selected standard, notes, approved lessons and past advice. "
                        "Supply subject for full records or query to search older calls."
                    ),
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "section": {"type": "string", "enum": enabled},
                            "subject": {"type": "string"},
                            "query": {"type": "string"},
                        },
                        "required": ["section"],
                        "additionalProperties": False,
                    },
                }
            )
        for section, description in DESCRIPTIONS.items():
            if section in enabled:
                tools.append(
                    {
                        "name": "lutz_" + section,
                        "description": description,
                        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
                    }
                )
        return tools

    def call(self, name, args):
        if (name == "lutz_context" and isinstance(args, dict)
                and set(args) in ({"section"}, {"section", "subject"}, {"section", "query"})):
            return self.workspace.context(**args)
        if not args:
            for section in DESCRIPTIONS:
                if name == "lutz_" + section:
                    return self.workspace.records(section)
        raise ValueError("Unknown tool or arguments.")
