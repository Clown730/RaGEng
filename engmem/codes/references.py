"""Find explicit clause references in code text and type them. No AI.

Only references with a clear textual cue are accepted ("in accordance with
25.4", "Table 9.6.3.4", "except as provided in 9.6.1.3"), so plain numbers
such as "0.5" or "2.5tf" are not mistaken for clauses. Edge types:

- refers_to      the source uses the target
- exception_in   the target holds an exception to the source ("except as provided in X")
- exception_to   the source is an exception to the target ("X need not be satisfied")
- applies_under  the source applies only under the target's condition ("if ... according to X")

Anything the rules cannot classify stays ``refers_to``; nothing is guessed.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass

from engmem.store.db import EdgeRow

MAX_CHAPTER = 30

REF = re.compile(
    r"(?<![\w.])"
    r"(?P<prefix>Table\s+|Eq\.\s*\(|Eq\.\s+|Equation\s*\(|Equations\s*\(|Chapter\s+|Chapters\s+)?"
    r"(?P<id>\d{1,2}(?:\.\d{1,3}){0,6})"
    r"(?P<sub>(?:\([a-z0-9]{1,3}\))*)"
)
CUE_BEFORE = re.compile(
    r"(?:in accordance with|according to|given in|provided in|permitted in|required in|"
    r"defined in|specified in|described in|of|in|per|by|to|from|with|under|satisfy|"
    r"satisfying|Section|Sections|and|or|through|,|;)\s*$"
)
# A number right after another standard's name is that standard's section.
EXTERNAL_BEFORE = re.compile(
    r"(?:\b(?:ASCE|SEI|ASTM|AASHTO|AWS|ISO|EN|IBC|ACI\s+(?!CODE-318)\d{3}(?:\.\d)?R?|Articles?)\b"
    # Another edition of this code, e.g. "ACI CODE- 318-19" (text may break after the hyphen).
    r"|\bACI\s+CODE-\s*318-(?!25\b)\d{2}\b)"
    r"(?:[^.;]|(?<=\d)\.(?=\d)){0,100}$"
)
UNIT_AFTER = re.compile(r"^\s*(?:MPa|mm|m\b|kN|N\b|psi|percent|%|in\.|times|×)")
EXCEPTION_IN = re.compile(
    r"(?:except (?:as )?(?:provided|permitted|required|given|specified|noted) in|"
    r"except for the cases? in|unless otherwise (?:permitted|provided|specified) in)[^.;]{0,40}$"
)
EXCEPTION_TO = re.compile(
    r"\bneed not\b|\bshall not apply\b|\bshall not be required\b|\bnot required\b"
)
CONDITION_START = re.compile(r"^\s*(?:If|Where|When|Unless)\b")
# Sentences, plus list items "(a) ..." so a "need not" in item (a) does not
# turn the lead-in's references into exceptions.
SENTENCE_SPLIT = re.compile(r"(?<=[.;:])\s+(?=[A-Z(])|\s+(?=\([a-z]\)\s+[A-Z])")
# Zero-width split so segment offsets line up with the sentence.
SEGMENT_SPLIT = re.compile(r"(?=,\s*but\b)|(?=,\s*and\s+(?:the|for)\b)")


@dataclass(frozen=True)
class RawRef:
    dst_ref: str  # as written, normalized: '25.4', 'Table 9.6.3.4', '26.12.8.1(a)', 'Chapter 25'
    target_id: str  # id to look up: '25.4', 'Table 9.6.3.4', '26.12.8.1', '25'
    edge_type: str
    evidence: str


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text)).strip()


def extract_references(src_id: str, text: str) -> list[RawRef]:
    refs: list[RawRef] = []
    body = normalize_text(text)
    # Drop the clause's own heading number so "9.6.1.2 As,min ..." is not a self-reference.
    body = re.sub(rf"^R?{re.escape(src_id.lstrip('R'))}\s*", "", body)
    for sentence in SENTENCE_SPLIT.split(body):
        for m in REF.finditer(sentence):
            ref = _accept(sentence, m)
            if ref is None:
                continue
            dst_ref, target_id = ref
            if target_id == src_id:
                continue
            before = sentence[: m.start()]
            if EXCEPTION_IN.search(before):
                edge = "exception_in"
            elif _in_condition(sentence, m):
                # "Where ... not required by 18.10.6.2, ..." is a condition,
                # even though it contains "not required".
                edge = "applies_under"
            elif _in_exception_segment(sentence, m) and not dst_ref.startswith("Table"):
                edge = "exception_to"
            else:
                edge = "refers_to"
            refs.append(RawRef(dst_ref, target_id, edge, sentence[:300]))
    # One edge per (target, type); keep the first evidence sentence.
    unique: dict[tuple[str, str], RawRef] = {}
    for r in refs:
        unique.setdefault((r.dst_ref, r.edge_type), r)
    return list(unique.values())


def _in_condition(sentence: str, m: re.Match) -> bool:
    """The reference sits in the leading "If/Where/When/Unless ..." part of
    the sentence, i.e. before the first comma."""
    if not CONDITION_START.match(sentence):
        return False
    comma = sentence.find(", ")
    return comma == -1 or m.start() < comma


def _in_exception_segment(sentence: str, m: re.Match) -> bool:
    """True when the reference sits in the same part of the sentence as a
    "need not ..." phrase ("9.6.1.1 and 9.6.1.2 need not be satisfied"), but
    not in a contrasting part (", but ... 9.7.5 apply")."""
    start = 0
    for part in SEGMENT_SPLIT.split(sentence):
        end = start + len(part)
        if start <= m.start() < end:
            return bool(EXCEPTION_TO.search(part))
        start = end
    return False


def _accept(sentence: str, m: re.Match) -> tuple[str, str] | None:
    prefix = (m.group("prefix") or "").strip()
    cid, sub = m.group("id"), m.group("sub")
    parts = cid.split(".")
    # Clause numbers never contain a 0 part, so "1.0" or "6.0" are plain numbers.
    if int(parts[0]) > MAX_CHAPTER or "0" in parts:
        return None
    after = sentence[m.end() :]
    if prefix.startswith("Chapter"):
        if "." in cid:
            return None
        return f"Chapter {cid}", cid
    if "." not in cid:
        return None
    if prefix.startswith("Table"):
        return f"Table {cid}{sub}", f"Table {cid}{sub}"
    if prefix.startswith("Eq"):
        return f"Eq. ({cid}{sub})", cid
    if after[:1].isalpha() or UNIT_AFTER.match(after):
        return None
    before = sentence[: m.start()]
    if not CUE_BEFORE.search(before) or EXTERNAL_BEFORE.search(before):
        return None
    return f"{cid}{sub}", cid


class Resolver:
    """Resolves target ids against the stored clauses and explains misses."""

    def __init__(
        self,
        known_ids: set[str],
        toc: list[tuple[str, int]],
        loaded_pages: set[int],
    ):
        self.known = known_ids
        self.loaded = loaded_pages
        ordered = sorted(toc, key=lambda t: t[1])
        self._toc_pages = [p for _, p in ordered]
        self._toc_page_of = dict(toc)

    def resolve(self, src_id: str, ref: RawRef) -> EdgeRow:
        dst_id = ref.target_id if ref.target_id in self.known else None
        if (
            dst_id is None
            and ref.target_id.startswith("Table ")
            and "(" in ref.target_id
        ):
            # "Table 6.6.3.1.1(a)" may be stored without its part letter.
            base = ref.target_id.split("(")[0]
            dst_id = base if base in self.known else None
        reason = None if dst_id else self._miss_reason(ref.target_id)
        return EdgeRow(
            src_id, ref.dst_ref, dst_id, ref.edge_type, "parser", reason, ref.evidence
        )

    def _miss_reason(self, target_id: str) -> str:
        bare = target_id.replace("Table ", "").split("(")[0].lstrip("R")
        section = ".".join(bare.split(".")[:2])
        start = self._toc_page_of.get(section)
        if start is None:
            chapter = section.split(".")[0]
            if not any(s.split(".")[0] == chapter for s in self._toc_page_of):
                return "unknown_page"  # contents for this chapter not loaded
            # Not in the contents (wrapped or missing line): bound the section
            # by its neighbours in the same chapter.
            start = self._neighbour_page(section, before=True)
            end = self._neighbour_page(section, before=False)
            if start is None or end is None:
                return "not_in_contents"
        else:
            i = bisect.bisect_right(self._toc_pages, start)
            end = self._toc_pages[i] if i < len(self._toc_pages) else start
        pages = range(start, max(start, end) + 1)
        if any(p not in self.loaded for p in pages):
            return "page_not_loaded"
        return "not_found"

    def _neighbour_page(self, section: str, *, before: bool) -> int | None:
        chapter, _, num = section.partition(".")
        if not num.isdigit():
            return None
        same = sorted(
            (int(s.split(".")[1]), p)
            for s, p in self._toc_page_of.items()
            if s.split(".")[0] == chapter and s.split(".")[1].isdigit()
        )
        if before:
            prior = [p for n, p in same if n < int(num)]
            return prior[-1] if prior else None
        later = [p for n, p in same if n > int(num)]
        return later[0] if later else None
