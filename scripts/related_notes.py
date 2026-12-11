"""Find and verify direct continuations across generated note sections."""

import json
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from scripts.llm_calls import call_with_retry
from scripts.llm_factory import get_llm
from scripts.note_sections import SECTION_ID, read_section_bodies
from scripts.prompts import RELATED_NOTES_ROLE
from scripts.recent_notes import index_note_documents, journal_date, unique_sections
from scripts.schemas import RELATED_NOTES_SCHEMA
from scripts.skill_loader import build_system_prompt
from scripts.utils import get_ai_note_index_path, get_relationships_path, safe_write_json

logger = logging.getLogger("mindraft")
STATE_VERSION = 1
CANDIDATES_PER_SECTION = 3
PAIRS_PER_REQUEST = 12
BODY_PREVIEW_LENGTH = 1_200
TERMS = re.compile(r"[\u3400-\u9fff]+|[a-z][a-z0-9]{2,}")
COMMON_WORDS = frozenset((
    "and are but for from had has how into its new not note of our the their this was were what when with you"
).split())


def _terms(title: str, summary: str) -> set[str]:
    text = unicodedata.normalize("NFKC", f"{title} {summary}").casefold()
    terms = set()
    for term in TERMS.findall(text):
        if term.isascii():
            if term not in COMMON_WORDS:
                terms.add(term)
        else:
            terms.update(term[index:index + 2] for index in range(len(term) - 1))
    return terms


def _candidate_pairs(sections: dict) -> set[tuple[str, str]]:
    """Shortlist sections with specific shared terms across source notes."""
    terms_by_section = {key: _terms(entry["title"] or "", entry["summary"])
                        for key, (_, entry) in sections.items()}
    postings = defaultdict(list)
    for key, terms in terms_by_section.items():
        for term in terms:
            postings[term].append(key)
    # Bound the search for popular terms, including repeated headings in a large vault.
    rare_limit = min(40, max(4, len(sections) // 8))
    candidates = set()
    for key, terms in terms_by_section.items():
        source = sections[key][1]["source"]
        shared = Counter()
        scores = Counter()
        for term in sorted(terms):
            matches = postings[term]
            if not 1 < len(matches) <= rare_limit:
                continue
            for other in matches:
                if sections[other][1]["source"] != source:
                    shared[other] += 1
                    scores[other] += 1 / len(matches)
        ranked = sorted((other for other in shared if shared[other] >= 2),
                        key=lambda other: (-scores[other], other))
        candidates.update(tuple(sorted((key, other))) for other in ranked[:CANDIDATES_PER_SECTION])
    return candidates


def _load_pairs(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(state, dict) or state.get("version") != STATE_VERSION:
        return {}
    pairs = state.get("pairs")
    if not isinstance(pairs, dict):
        return {}

    valid = {}
    for key, record in pairs.items():
        endpoints = tuple(key.split(" "))
        if (len(endpoints) != 2 or endpoints[0] >= endpoints[1]
                or not all(SECTION_ID.fullmatch(endpoint) for endpoint in endpoints)
                or not isinstance(record, dict)):
            continue
        fingerprints = record.get("fingerprints")
        reason = record.get("reason")
        if (isinstance(fingerprints, list) and len(fingerprints) == 2
                and all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in fingerprints)
                and "reason" in record
                and (reason is None or isinstance(reason, str) and 0 < len(reason.strip()) <= 120)):
            valid[endpoints] = {"fingerprints": fingerprints, "reason": reason}
    return valid


def _section_evidence(ai_notes_dir, indexed, sections, section_ids, *, loaded=None):
    selected_by_path = defaultdict(list)
    for section_id in sorted(section_ids):
        selected_by_path[sections[section_id][0]].append(section_id)
    loaded = loaded or {}
    evidence = {}
    for path, selected in selected_by_path.items():
        bodies = loaded.get(path)
        if bodies is None:
            document_ids = {item["section_id"] for item in indexed[path][1]}
            try:
                bodies = read_section_bodies(ai_notes_dir / path, document_ids)
            except (OSError, ValueError):
                continue
        for section_id in selected:
            if section_id not in bodies:
                continue
            entry = sections[section_id][1]
            body = bodies[section_id]
            content = {"date": journal_date(Path(entry["source"]).name), "title": entry["title"] or "",
                       "summary": entry["summary"], "text": body}
            fingerprint = sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()
            evidence[section_id] = ({**content, "text": body[:BODY_PREVIEW_LENGTH]}, fingerprint)
    return evidence


def _verify_pairs(batch, evidence, llm, prompt):
    section_keys = dict.fromkeys(endpoint for pair in batch for endpoint in pair)
    numbers = {key: number for number, key in enumerate(section_keys, start=1)}
    payload = {
        "sections": {numbers[key]: evidence[key][0] for key in section_keys},
        "pairs": {number: [numbers[key] for key in pair] for number, pair in enumerate(batch, start=1)},
    }

    def validate_numbers(result):
        found = [link["pair"] for link in result["links"]]
        if len(found) != len(set(found)) or any(number > len(batch) for number in found):
            raise ValueError("关联结果包含重复或不存在的候选编号")

    result = call_with_retry(llm, prompt, json.dumps(payload, ensure_ascii=False), RELATED_NOTES_SCHEMA,
                             validate_result=validate_numbers)
    return {link["pair"]: link["reason"].strip() for link in result["links"]}


def generate_related_notes(config: dict, *, dry_run: bool = False):
    ai_notes_dir = Path(config["notes_vault_path"]).expanduser() / "ai_notes"
    state_path = get_relationships_path(config)
    previous = _load_pairs(state_path)
    indexed = index_note_documents(ai_notes_dir, get_ai_note_index_path(config), read_only=True)
    sections = unique_sections(indexed)
    candidates = _candidate_pairs(sections)
    candidates.update(pair for pair, record in previous.items() if record["reason"]
                      and all(endpoint in sections for endpoint in pair)
                      and sections[pair[0]][1]["source"] != sections[pair[1]][1]["source"])
    evidence = _section_evidence(ai_notes_dir, indexed, sections, {key for pair in candidates for key in pair})
    pairs = {}
    pending = []
    for pair in sorted(candidates):
        if not all(key in evidence for key in pair):
            continue
        fingerprints = [evidence[key][1] for key in pair]
        if pair in previous and previous[pair]["fingerprints"] == fingerprints:
            pairs[pair] = previous[pair]
        else:
            pending.append(pair)

    if pending:
        try:
            llm = get_llm(config)
            prompt = build_system_prompt("related_notes", RELATED_NOTES_ROLE, config)
        except (ValueError, OSError) as exc:
            logger.warning("无法准备笔记关联：%s", type(exc).__name__)
            pending = []
        for start in range(0, len(pending), PAIRS_PER_REQUEST):
            batch = pending[start:start + PAIRS_PER_REQUEST]
            try:
                reasons = _verify_pairs(batch, evidence, llm, prompt)
            except Exception as exc:
                logger.warning("%d 对笔记关联待下次重试：%s", len(batch), type(exc).__name__)
                continue
            for number, pair in enumerate(batch, start=1):
                pairs[pair] = {"fingerprints": [evidence[key][1] for key in pair], "reason": reasons.get(number)}

    if not dry_run and pairs != previous:
        state = {"version": STATE_VERSION, "pairs": {" ".join(pair): record for pair, record in sorted(pairs.items())}}
        try:
            safe_write_json(state_path, state)
            logger.info("笔记关联已更新：%d 对已核对，%d 对有明确关联",
                        len(pairs), sum(record["reason"] is not None for record in pairs.values()))
        except OSError as exc:
            logger.warning("无法保存笔记关联：%s", exc)


def related_sections(state_path, ai_notes_dir, indexed, sections, document_path, document_bodies):
    """Resolve current links for the open document, omitting stale or missing targets."""
    links = {}
    pairs = {pair: record for pair, record in _load_pairs(state_path).items()
             if record["reason"] and any(key in document_bodies for key in pair)
             and all(key in sections for key in pair)
             and sections[pair[0]][1]["source"] != sections[pair[1]][1]["source"]}
    evidence = _section_evidence(ai_notes_dir, indexed, sections, {key for pair in pairs for key in pair},
                                 loaded={document_path: document_bodies})
    for pair, record in pairs.items():
        if (not all(key in evidence for key in pair)
                or record["fingerprints"] != [evidence[key][1] for key in pair]):
            continue
        left, right = pair
        for source, target in ((left, right), (right, left)):
            if source in document_bodies:
                links.setdefault(source, []).append((sections[target][1], record["reason"]))
    return {key: sorted(items, key=lambda item: item[0]["source"], reverse=True) for key, items in links.items()}
