"""Render a section's verified neighbors as a note-centered graph."""

from html import escape
from pathlib import Path

from scripts.note_sections import section_href
from scripts.recent_notes import journal_date


def _title(entry):
    return entry["title"] or Path(entry["source"]).stem


def _date(entry):
    return journal_date(Path(entry["source"]).name)


def _neighbor_order(link):
    entry, _ = link
    date = _date(entry)
    return date is None, date or "", _title(entry).casefold(), entry["section_id"]


def _note_card(entry, context, *, current=False):
    title = escape(_title(entry))
    href = escape(section_href(entry["section_id"], query=context))
    date = _date(entry)
    metadata = f'<time datetime="{date}">{date}</time>' if date else escape(Path(entry["source"]).stem)
    label = '<span class="relationship-current">当前段落</span>' if current else ""
    return (f'<a class="relationship-note" href="{href}">{label}'
            f'<span class="relationship-date">{metadata}</span><strong>{title}</strong></a>')


def render_note_graph(entry, links, context):
    """Use the same fingerprint-checked edges as the reader's related links."""
    header = f'<section id="{entry["section_id"]}" class="note-reader-section"><h1>笔记关系图</h1>'
    if not links:
        return f'{header}<p class="relationship-empty">这个段落暂无已核验的关联。</p></section>'

    branches = []
    for target, reason in sorted(links, key=_neighbor_order):
        target_id = target["section_id"]
        title = escape(_title(target))
        reason_id = f"relationship-reason-{target_id}"
        branches.append(f"""
<li class="relationship-branch">
  <div class="relationship-wire">
    <button type="button" class="relationship-select" hidden aria-pressed="false"
      aria-controls="{reason_id}" aria-label="查看与「{title}」的关联理由" title="查看关联理由"></button>
  </div>
  <div class="relationship-card">
    {_note_card(target, context)}
    <p id="{reason_id}" class="relationship-reason">{escape(reason)}</p>
  </div>
</li>""")

    return f"""{header}
<div class="relationship-map">
  <div class="relationship-origin"><div class="relationship-card">
    {_note_card(entry, context, current=True)}
  </div></div>
  <ol class="relationship-branches" aria-label="按日期排列的相关段落">{''.join(branches)}</ol>
</div></section>"""
