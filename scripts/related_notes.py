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
from scripts.obsidian_links import write_verified_links
from scripts.prompts import RELATED_NOTES_ROLE
from scripts.recent_notes import index_note_documents, journal_date, unique_sections
from scripts.schemas import RELATED_NOTES_SCHEMA
from scripts.skill_loader import build_system_prompt
from scripts.utils import get_ai_note_index_path, get_relationships_path, safe_write_json

logger = logging.getLogger("mindraft")
STATE_VERSION = 1
# Increment when existing decisions need to be checked under new verification rules.
VERIFICATION_VERSION = 2
CANDIDATES_PER_SECTION = 3
BODY_CANDIDATES_PER_SECTION = 2
PAIRS_PER_REQUEST = 4
BODY_PREVIEW_LENGTH = 1_200
MARKDOWN_COMMENT = re.compile(r"<!--.*?(?:-->|$)", re.DOTALL)
TERMS = re.compile(r"[\u3400-\u9fff]+|[a-z][a-z0-9]{2,}")
COMMON_WORDS = frozenset((
    "and are but for from had has how into its new not note of our the their this was were what when with you"
).split())


def _terms(text: str, han_width: int) -> set[str]:
    text = unicodedata.normalize("NFKC", text).casefold()
    terms = set()
    for term in TERMS.findall(text):
        if term.isascii():
            if term not in COMMON_WORDS:
                terms.add(term)
        else:
            terms.update(term[index:index + han_width] for index in range(len(term) - han_width + 1))
    return terms


def _shortlist_pairs(sections, terms_by_section, limit, *, headline_terms=None):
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
            # A whole word can name a project, ticket or task on its own. The
            # body search also uses longer Chinese terms to limit incidental matches.
            weight = 2 if headline_terms is not None and term.isascii() else 1
            for other in matches:
                if sections[other][1]["source"] == source:
                    continue
                shared[other] += weight
                emphasized = headline_terms is not None and (
                    term in headline_terms[key] or term in headline_terms[other]
                )
                scores[other] += weight * (2 if emphasized else 1) / len(matches)
        ranked = sorted((other for other in shared if shared[other] >= 2),
                        key=lambda other: (-scores[other], other))
        candidates.update(tuple(sorted((key, other))) for other in ranked[:limit])
    return candidates


def _candidate_pairs(sections, evidence):
    """Shortlist specific overlaps across source notes, using separate body slots."""
    headlines = {key: f'{entry["title"] or ""} {entry["summary"]}'
                 for key, (_, entry) in sections.items() if key in evidence}
    headline_pairs = _shortlist_pairs(
        sections, {key: _terms(text, 2) for key, text in headlines.items()}, CANDIDATES_PER_SECTION
    )
    body_headlines = {key: _terms(headlines[key], 3) for key in evidence}
    body_terms = {key: body_headlines[key] | _terms(content["text"], 3)
                  for key, (content, _) in evidence.items()}
    return headline_pairs | _shortlist_pairs(sections, body_terms, BODY_CANDIDATES_PER_SECTION,
                                             headline_terms=body_headlines)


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
            fingerprint = sha256(json.dumps([VERIFICATION_VERSION, content], ensure_ascii=False).encode()).hexdigest()
            preview = MARKDOWN_COMMENT.sub(" ", body[:BODY_PREVIEW_LENGTH]).strip()
            evidence[section_id] = ({**content, "text": preview}, fingerprint)
    return evidence


def _verify_pairs(batch, evidence, llm, prompt):
    section_keys = dict.fromkeys(endpoint for pair in batch for endpoint in pair)
    numbers = {key: number for number, key in enumerate(section_keys, start=1)}
    numbered_sections = {}
    for key, number in numbers.items():
        content = evidence[key][0]
        lines = [content["title"], content["summary"], *content["text"].splitlines()]
        numbered_sections[number] = {
            "date": content["date"],
            "lines": dict(enumerate((line.strip() for line in lines if line.strip()), start=1)),
        }
    payload = {
        "sections": numbered_sections,
        "pairs": {number: [numbers[key] for key in pair] for number, pair in enumerate(batch, start=1)},
    }

    def validate_links(result):
        found = [link["pair"] for link in result["links"]]
        if len(found) != len(set(found)) or any(number > len(batch) for number in found):
            raise ValueError("关联结果包含重复或不存在的候选编号")
        for link in result["links"]:
            endpoints = payload["pairs"][link["pair"]]
            if any(line not in numbered_sections[endpoint]["lines"]
                   for endpoint, line in zip(endpoints, link["evidence"])):
                raise ValueError("关联引文编号未出现在对应片段中")

    result = call_with_retry(llm, prompt, json.dumps(payload, ensure_ascii=False), RELATED_NOTES_SCHEMA,
                             validate_result=validate_links)
    return {link["pair"]: link["reason"].strip() for link in result["links"]}


def generate_related_notes(config: dict, *, dry_run: bool = False):
    ai_notes_dir = Path(config["notes_vault_path"]).expanduser().resolve() / "ai_notes"
    state_path = get_relationships_path(config)
    previous = _load_pairs(state_path)
    indexed = index_note_documents(ai_notes_dir, get_ai_note_index_path(config), read_only=True)
    sections = unique_sections(indexed)
    evidence = _section_evidence(ai_notes_dir, indexed, sections, sections)
    candidates = _candidate_pairs(sections, evidence)
    candidates.update(pair for pair, record in previous.items() if record["reason"]
                      and all(endpoint in sections for endpoint in pair)
                      and sections[pair[0]][1]["source"] != sections[pair[1]][1]["source"])
    pairs = {}
    pending = []
    for pair in sorted(candidates):
        if not all(key in evidence for key in pair):
            continue
        fingerprints = [evidence[key][1] for key in pair]
        if pair in previous:
            # Retain the retry target if a batch fails. The viewer checks the
            # fingerprints and hides decisions that are stale or predate this policy.
            pairs[pair] = previous[pair]
        if pair not in previous or previous[pair]["fingerprints"] != fingerprints:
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
            checked = [record for pair, record in pairs.items()
                       if record["fingerprints"] == [evidence[key][1] for key in pair]]
            logger.info("笔记关联已更新：%d 对已核对，%d 对有明确关联",
                        len(checked), sum(record["reason"] is not None for record in checked))
        except OSError as exc:
            logger.warning("无法保存笔记关联：%s", exc)
            pairs = previous
    if not dry_run:
        write_verified_links(ai_notes_dir, indexed, sections, _verified_pairs(pairs, sections, evidence))


def _verified_pairs(pairs, sections, evidence):
    for (left, right), record in pairs.items():
        if (record["reason"] and left in evidence and right in evidence
                and sections[left][1]["source"] != sections[right][1]["source"]
                and record["fingerprints"] == [evidence[left][1], evidence[right][1]]):
            yield left, right, record["reason"]


def verified_related_pairs(state_path, ai_notes_dir, indexed, sections):
    pairs = _load_pairs(state_path)
    endpoints = {key for pair, record in pairs.items() if record["reason"] and all(item in sections for item in pair)
                 for key in pair}
    evidence = _section_evidence(ai_notes_dir, indexed, sections, endpoints)
    return _verified_pairs(pairs, sections, evidence)


def refresh_obsidian_links(config: dict):
    """Remove stale links after a single-note refresh without using a model."""
    ai_notes_dir = Path(config["notes_vault_path"]).expanduser().resolve() / "ai_notes"
    indexed = index_note_documents(ai_notes_dir, get_ai_note_index_path(config), read_only=True)
    sections = unique_sections(indexed)
    write_verified_links(ai_notes_dir, indexed, sections,
                         verified_related_pairs(get_relationships_path(config), ai_notes_dir, indexed, sections))


def related_sections(state_path, ai_notes_dir, indexed, sections, document_path, document_bodies):
    """Resolve current links for the open document, omitting stale or missing targets."""
    links = {}
    pairs = {pair: record for pair, record in _load_pairs(state_path).items()
             if record["reason"] and any(key in document_bodies for key in pair)
             and all(key in sections for key in pair)
             and sections[pair[0]][1]["source"] != sections[pair[1]][1]["source"]}
    evidence = _section_evidence(ai_notes_dir, indexed, sections, {key for pair in pairs for key in pair},
                                 loaded={document_path: document_bodies})
    for left, right, reason in _verified_pairs(pairs, sections, evidence):
        for source, target in ((left, right), (right, left)):
            if source in document_bodies:
                links.setdefault(source, []).append((sections[target][1], reason))
    return {key: sorted(items, key=lambda item: item[0]["source"], reverse=True) for key, items in links.items()}
