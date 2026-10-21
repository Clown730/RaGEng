"""Conversation state, stored explicitly instead of re-reading chat history."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class ConversationState:
    # Ordered result list of the last project search ("the second one", "School 3").
    results: list[str] = field(default_factory=list)
    previous_results: list[str] = field(default_factory=list)
    filters: dict[str, str] = field(default_factory=dict)
    selected_project: str | None = None
    code_doc: str | None = None  # e.g. 'ACI318M-25'
    last_code_entry: str | None = None
    last_field: str | None = None
    turns: int = 0

    def set_results(self, ids: list[str], filters: dict[str, str]) -> None:
        self.previous_results = self.results
        self.results = ids
        self.filters = filters
        if len(ids) == 1:
            self.selected_project = ids[0]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "ConversationState":
        if not data:
            return cls()
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)
