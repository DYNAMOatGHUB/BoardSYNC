"""
Reference material for a lecture: what the subject's books / papers / slides / syllabus say.

The edge server copies the subject's extracted text into <session>/reference/ (one .txt per resource plus
manifest.json) before the evaluation runs. Here we pick the parts that matter for THIS lecture:

  * for every expected topic, the passages of the reference that talk about it (what it should contain)
  * the passages that best match what the teacher actually said and wrote on the board
  * a short outline of each resource (its headings), so missing topics can be spotted

A reference can be a whole textbook, so only a few thousand characters go into the prompt
(REFERENCE_CHARS, default 6000). Plain keyword scoring (BM25) is used: no extra model, no GPU.
"""

import os
import re
import json
import math
from collections import Counter

BUDGET = int(os.getenv("REFERENCE_CHARS", "6000"))
CHUNK = 900

_STOP = set("""a an and are as at be but by for from has have he her his i if in into is it its of on or our she so
that the their them then there these they this to was we were what when which who will with you your not no yes can
do does did how why also than very just about over under more most some any all each other such only own same too
""".split())


def _tokens(text: str) -> list:
    return [w for w in re.findall(r"[a-zA-Z0-9][a-zA-Z0-9'\-]{1,}", text.lower()) if w not in _STOP and len(w) > 2]


def load(session_dir: str):
    """(manifest, [(title, text), ...]) or (None, []) when this lecture has no reference folder."""
    refdir = os.path.join(session_dir, "reference")
    mpath = os.path.join(refdir, "manifest.json")
    if not os.path.exists(mpath):
        return None, []
    with open(mpath, encoding="utf-8") as f:
        manifest = json.load(f)
    docs = []
    for r in manifest.get("resources", []):
        p = os.path.join(refdir, r["id"] + ".txt")
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                docs.append((r["title"], f.read()))
    return manifest, docs


def _chunks(text: str) -> list:
    """Paragraph-packed pieces of about CHUNK characters."""
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        while len(para) > CHUNK * 1.5:                 # a huge paragraph: cut at a sentence end if possible
            cut = para.rfind(". ", 0, CHUNK)
            cut = cut + 1 if cut > CHUNK // 2 else CHUNK
            out.append(para[:cut].strip())
            para = para[cut:].strip()
        if cur and len(cur) + len(para) > CHUNK:
            out.append(cur)
            cur = ""
        cur = (cur + "\n" + para).strip()
    if cur:
        out.append(cur)
    return out


def _outline(text: str, limit: int = 30) -> list:
    """Short heading-like lines (chapter / section titles, slide titles)."""
    heads = []
    for line in text.splitlines():
        line = line.strip()
        if 3 < len(line) <= 70 and not line.endswith((".", ",", ";")) and re.search(r"[A-Za-z]{3}", line):
            if re.match(r"^(chapter|unit|module|section|lesson|topic|\d+(\.\d+)*[\s.)]|\[slide)", line, re.I) or line.isupper() \
                    or line.istitle():
                heads.append(line)
        if len(heads) >= limit:
            break
    return heads


class _Index:
    """BM25 over all chunks of all resources."""

    def __init__(self, docs):
        self.items = []                    # (title, n, text, Counter, length)
        for title, text in docs:
            for n, c in enumerate(_chunks(text), 1):
                toks = _tokens(c)
                self.items.append((title, n, c, Counter(toks), max(1, len(toks))))
        self.df = Counter()
        for it in self.items:
            self.df.update(it[3].keys())
        self.avg = (sum(it[4] for it in self.items) / len(self.items)) if self.items else 1

    def score(self, query_tokens: Counter, i: int) -> float:
        title, n, text, tf, ln = self.items[i]
        N = len(self.items)
        s = 0.0
        for term, qw in query_tokens.items():
            f = tf.get(term)
            if not f:
                continue
            idf = math.log(1 + (N - self.df[term] + 0.5) / (self.df[term] + 0.5))
            s += qw * idf * (f * 2.2) / (f + 1.2 * (0.25 + 0.75 * ln / self.avg))
        return s

    def top(self, query: str, k: int, exclude: set) -> list:
        q = Counter(_tokens(query))
        if not q:
            return []
        q = Counter({t: 1 + math.log(c) for t, c in q.items()})
        ranked = sorted(((self.score(q, i), i) for i in range(len(self.items))), reverse=True)
        return [i for sc, i in ranked if sc > 0 and i not in exclude][:k]


def build_rag(session_dir: str, topics: list, subject: str, transcript: str, visual: str):
    """
    The text for the curriculum agent's `rag_context`, plus a small dict describing what was used (it is stored
    in evaluation_report.json so the monitor can show "compared against ...").
    """
    manifest, docs = load(session_dir)
    topics = [t for t in (topics or []) if t and t.strip()]
    head = []
    if subject:
        head.append(f"Subject: {subject}")
    if topics:
        head.append("Topics this lecture should cover:\n" + "\n".join(f"  - {t}" for t in topics))

    docs = [(t, x) for t, x in docs if x.strip()]
    if not docs:
        note = ("No reference material is stored for this subject, so the lecture is judged on its own content "
                "only. Do not invent what the syllabus 'should' contain.")
        text = "\n".join(head + ["", note]) if head else "No syllabus topics provided. Evaluate based on content observed."
        return text, {"used": False, "subject": subject, "topics": topics, "resources": [], "excerpts": 0}

    idx = _Index(docs)
    picked, used_chars = [], 0
    cap_topic, cap_total = int(BUDGET * 0.45), BUDGET

    def take(i, cap):
        nonlocal used_chars
        if i in picked or used_chars >= cap:
            return
        used_chars += len(idx.items[i][2])
        picked.append(i)

    # 1) what the reference says about each expected topic
    per_topic = max(1, 3 // max(1, len(topics))) if topics else 0
    for t in topics:
        for i in idx.top(t + " " + subject, per_topic, set(picked)):
            take(i, cap_topic)
    # 2) what best matches the lecture itself
    lecture = (transcript or "")[:60000] + "\n" + (visual or "")[:20000]
    for i in idx.top(lecture, 50, set(picked)):
        if used_chars >= cap_total - 300:
            break
        take(i, cap_total)

    picked.sort()
    parts = []
    outline_lines = []
    for title, text in docs:
        h = _outline(text)
        if h:
            outline_lines.append(f"{title}: " + "; ".join(h[:12]))
    for i in picked:
        title, n, c, _, _ = idx.items[i]
        parts.append(f"[{title}, part {n}]\n{c}")

    rag = "\n".join(head)
    rag += ("\n\nREFERENCE MATERIAL for this subject (the approved books / notes / syllabus). Treat it as the "
            "standard the lecture is checked against.\n")
    if outline_lines:
        rag += "Contents of the reference:\n" + "\n".join("  " + o for o in outline_lines)[:1500] + "\n\n"
    rag += "Relevant passages:\n" + "\n\n".join(parts)
    info = {"used": True, "subject": subject, "topics": topics, "excerpts": len(picked),
            "resources": [{"title": r["title"], "kind": r["kind"], "chars": r["chars"]}
                          for r in (manifest or {}).get("resources", [])]}
    return rag, info
