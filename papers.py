#!/usr/bin/env python3
"""papers — fetch title/authors/date/abstract for many papers at once, optionally full text.

Usage:
  papers 2604.09408 2508.21456 https://aclanthology.org/2026.emnlp-main.1236/ ...
  papers -f ids.txt            # one ID/URL per line, '#' comments ok
  papers --search "gui agent clarification" -n 20   # add top arXiv hits for a query
  papers --full 2604.09408     # full text as Markdown in ~/.cache/papers/<id>.md + section outline
  papers --json ...            # JSON lines instead of Markdown

Full text: arXiv papers come from the arXiv HTML version (sections and tables intact); others
from the PDF (pdftotext reading order, with <!-- page N --> markers; verify tables against the PDF).

Sources:
  arXiv IDs/URLs   -> arXiv API, one batched request (no browser needed)
  everything else  -> landing pages fetched concurrently (plain HTTP, no browser), reading the
                      citation_* meta tags most publishers expose (ACL, PMLR, NeurIPS, ACM...)
Problems are reported per paper, never as a crash: BLOCKED (human-verification page, e.g.
OpenReview), BLOCKED or PAYWALLED (HTTP 401-403), RATE-LIMITED, or arXiv API unreachable.
For blocked or paywalled papers, download the PDF in a browser and pass its local path.
"""
import argparse, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

CACHE = os.path.expanduser("~/.cache/papers")
UA = "Mozilla/5.0 (compatible; papers-cli/2.0; personal research script)"
ARXIV_RE = re.compile(r"(?:arxiv\.org/(?:abs|pdf|html)/)?(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?$", re.I)
ACL_RE = re.compile(r"^(?:https?://aclanthology\.org/)?(\d{4}\.[a-z0-9-]+\.\d+|[A-Z]\d{2}-\d{4})/?(?:\.pdf)?$", re.I)
BLOCK_MARKERS = ("verifying your browser", "challenge verification", "are you a robot",
                 "complete the check below", "just a moment...")

class PaperPage(HTMLParser):
    """Reads a paper landing page: citation_* meta tags (exposed by ACL, PMLR, NeurIPS, ACM,
    OpenReview and most publishers), plus abstract blocks and the first visible text."""
    ABSTRACT_CLASSES = ("abstract", "acl-abstract")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta, self.title, self.abstract, self.text = {}, "", [], []
        self.in_title = self.in_abs = self.skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("name") and a.get("content"):
            self.meta.setdefault(a["name"].lower(), []).append(a["content"].strip())
        elif tag == "title":
            self.in_title = 1
        elif tag in ("script", "style"):
            self.skip += 1
        elif self.in_abs:
            self.in_abs += 1
        elif any(c in (a.get("class") or "").split() for c in self.ABSTRACT_CLASSES) or a.get("id") == "abstract":
            self.in_abs = 1

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = 0
        elif tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif self.in_abs:
            self.in_abs -= 1

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_title:
            self.title += data
        if self.in_abs:
            self.abstract.append(data)
        if sum(map(len, self.text)) < 3000:
            self.text.append(data)

    def record(self):
        m = lambda n: self.meta.get(n, [])
        sp = lambda s: re.sub(r"\s+", " ", s or "").strip()
        return {
            "title": sp((m("citation_title") or [self.title])[0]),
            "authors": m("citation_author"),
            "date": (m("citation_publication_date") or m("citation_date") or [""])[0],
            "venue": (m("citation_conference_title") or m("citation_journal_title") or [""])[0],
            "pdf": (m("citation_pdf_url") or [""])[0],
            "abstract": re.sub(r"^\s*Abstract:?\s*", "", sp((m("citation_abstract") or [""])[0]
                                                          or "".join(self.abstract)
                                                          or (m("description") or [""])[0]), flags=re.I),
        }


def http_get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.geturl()


def norm_title(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())


def arxiv_api(params, tries=3):
    """Queries the arXiv API, retrying on rate limits and timeouts (arXiv asks for ~3 s between
    calls). Raises after the last try; callers turn that into per-paper errors."""
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(params)
    for attempt in range(tries):
        try:
            body, _ = http_get(url, timeout=30)
            return ET.fromstring(body)
        except (urllib.error.URLError, TimeoutError, ET.ParseError) as e:
            retryable = not isinstance(e, urllib.error.HTTPError) or e.code in (429, 500, 502, 503)
            if attempt == tries - 1 or not retryable:
                raise
            time.sleep(3 * (attempt + 1))


def fetch_arxiv(ids):
    if not ids:
        return []
    try:
        root = arxiv_api({"id_list": ",".join(ids), "max_results": len(ids)})
    except Exception as e:
        return [{"id": f"arXiv:{i}", "url": f"https://arxiv.org/abs/{i}",
                 "error": f"arXiv API unreachable ({e}); try again in a minute"} for i in ids]
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for e in root.findall("a:entry", ns):
        aid = re.search(r"(\d{4}\.\d{4,5})", e.findtext("a:id", "", ns)).group(1)
        sp = lambda s: re.sub(r"\s+", " ", s or "").strip()
        out.append({
            "id": f"arXiv:{aid}", "url": f"https://arxiv.org/abs/{aid}",
            "title": sp(e.findtext("a:title", "", ns)),
            "authors": [sp(a.findtext("a:name", "", ns)) for a in e.findall("a:author", ns)],
            "date": e.findtext("a:published", "", ns)[:10], "venue": "arXiv",
            "pdf": f"https://arxiv.org/pdf/{aid}",
            "abstract": sp(e.findtext("a:summary", "", ns)),
        })
    found = {r["id"] for r in out}
    out += [{"id": f"arXiv:{i}", "url": f"https://arxiv.org/abs/{i}", "error": "not found"}
            for i in ids if f"arXiv:{i}" not in found]
    return out


def fetch_page(url):
    def err(msg):
        return {"id": url, "url": url, "error": msg}
    check = err("BLOCKED by a human-verification page: open it in a browser and pass the check, "
                "or download the PDF and pass its local path")
    try:
        body, final = http_get(url, timeout=45)
    except urllib.error.HTTPError as e:
        if e.code in (401, 402, 403):
            return err(f"BLOCKED or PAYWALLED (HTTP {e.code}): open it in a browser (log in if your "
                       "library has access), download the PDF and pass its local path")
        if e.code in (429, 503):
            return err(f"RATE-LIMITED (HTTP {e.code}): wait a few minutes and retry")
        return err(f"HTTP {e.code}")
    except Exception as e:
        return err(f"fetch failed: {e}")
    p = PaperPage()
    p.feed(body.decode("utf-8", "ignore"))
    rec = {"id": url, "url": url, **p.record()}
    if any(mk in " ".join(p.text).lower() for mk in BLOCK_MARKERS):
        return check
    if not rec["title"]:
        return err("NO METADATA: the page has no paper details without JavaScript or a login "
                   "(e.g. IEEE Xplore), or it is not a paper page. Open it in a browser, download the "
                   "PDF and pass its local path")
    if rec["pdf"]:
        rec["pdf"] = urllib.parse.urljoin(final, rec["pdf"])
    return rec


def fetch_pages(urls):
    with ThreadPoolExecutor(max_workers=8) as ex:
        return list(ex.map(fetch_page, urls))


class ArxivHTML(HTMLParser):
    """Converts arXiv's LaTeXML HTML (arxiv.org/html/<id>) to Markdown: headings, paragraphs,
    lists, tables, captions, and math as $latex$. Skips page chrome outside <article>."""
    SKIP = {"script", "style", "nav", "footer", "header", "button", "annotation", "annotation-xml", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.buf = [], []
        self.in_article = self.skip = self.math = 0
        self.row = self.cell = None
        self.list_depth = 0

    def flush(self, prefix="", suffix=""):
        t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf = []
        if t:
            self.out.append(prefix + t + suffix)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "article":
            self.in_article += 1
        if not self.in_article:
            return
        if tag in self.SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "math":
            self.buf.append(f" ${a.get('alttext', '').strip()}$ ")
            self.math += 1
        elif self.math:
            return
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "figcaption", "caption", "div") and self.cell is None:
            self.flush()
        elif tag == "table":
            self.flush()
            self.out.append("")
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell, self.buf = "", []
        elif tag == "br":
            self.buf.append(" ")

    def handle_endtag(self, tag):
        if tag == "article":
            self.flush()
            self.in_article -= 1
        if not self.in_article:
            return
        if tag in self.SKIP and self.skip:
            self.skip -= 1
            return
        if self.skip:
            return
        if tag == "math":
            self.math = max(0, self.math - 1)
            return
        if self.math:
            return
        if tag[0] == "h" and tag[1:].isdigit():
            self.flush("\n" + "#" * int(tag[1]) + " ", "\n")
        elif tag == "li":
            self.flush("- ")
        elif tag in ("figcaption", "caption"):
            self.flush("\n*", "*\n")
        elif tag in ("td", "th") and self.row is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.buf)).strip().replace("|", "\\|"))
            self.cell, self.buf = None, []
        elif tag == "tr" and self.row is not None:
            if any(self.row):
                self.out.append("| " + " | ".join(self.row) + " |")
            self.row = None
        elif tag == "table":
            self.out.append("")
        elif tag in ("p", "div") and self.cell is None:
            self.flush("", "\n")

    def handle_data(self, data):
        if self.in_article and not self.skip and not self.math:
            self.buf.append(data)


def pdf_pages(pdf):
    """Page texts in reading order: pdftotext (poppler) if installed, else pypdf, else None."""
    if shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", pdf, "-"], capture_output=True, text=True, timeout=180).stdout
        return out.split("\f")
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    return [pg.extract_text() or "" for pg in PdfReader(pdf).pages]


def pdf_title(pdf):
    try:
        if shutil.which("pdfinfo"):
            info = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True).stdout
            return (re.search(r"(?m)^Title:\s*(.+)$", info) or [None, ""])[1].strip()
        from pypdf import PdfReader
        return ((PdfReader(pdf).metadata or {}).get("/Title") or "").strip()
    except Exception:
        return ""


def pdf_headings(text):
    """Marks section headings in pdftotext output as Markdown so PDF papers get an outline too.
    Handles '1\\n\\nIntroduction' (number and title split), '3.1 Setup', and named sections."""
    named = re.compile(r"(Abstract|References|Bibliography|Limitations|Ethics Statement|"
                       r"Acknowledg(e)?ments|Conclusions?|Appendix( [A-Z])?)")
    num = re.compile(r"(\d{1,2}|[A-H])(?:\.(\d{1,2}))?\.?")

    def is_title(s):
        return (3 <= len(s) <= 80 and s[0].isupper() and not s.endswith((".", ","))
                and re.search(r"[a-z]{3}|[A-Z]{4}", s) is not None
                and not re.search(r"Universit|Institut|College|Laborator|Inc\b|@|\d{3}", s))

    lines, out, top, sub, i = text.split("\n"), [], 0, 0, 0
    while i < len(lines):
        l = lines[i].strip()
        if named.fullmatch(l):
            out.append("## " + l)
            i += 1
            continue
        # "3.1 Title" on one line, or the number alone with the title on the next non-blank line
        m, head, skip = None, None, 0
        parts = l.split(None, 1)
        if parts and num.fullmatch(parts[0]):
            if len(parts) == 2 and is_title(parts[1]):
                m, head = num.fullmatch(parts[0]), parts[1]
            elif len(parts) == 1:
                j = i + 1
                while j < len(lines) and j <= i + 2 and not lines[j].strip():
                    j += 1
                if j < len(lines) and is_title(lines[j].strip()):
                    m, head, skip = num.fullmatch(parts[0]), lines[j].strip(), j - i
        if m:
            major = int(m.group(1)) if m.group(1).isdigit() else ord(m.group(1)) - ord("A") + 101
            minor = int(m.group(2)) if m.group(2) else 0
            # Section numbers only ever advance (by at most 2, since pdftotext sometimes loses one):
            # this filters out stray numbers from tables and figures.
            if major >= 101 and top < 101:
                ok_top = major == 101 and top > 2
            else:
                ok_top = top < major <= top + 2
            if not minor and ok_top:
                top, sub = major, 0
                out.append(f"## {parts[0]} {head}")
                i += 1 + skip
                continue
            if minor and ((major == top and sub < minor <= sub + 3) or (ok_top and minor == 1)):
                top, sub = major, minor
                out.append(f"### {parts[0]} {head}")
                i += 1 + skip
                continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def wrap_long_lines(md, limit=1200):
    """Splits long prose lines at sentence ends so file readers that truncate long lines
    (e.g. at 2000 chars) never silently drop text. Table rows are left intact."""
    out = []
    for line in md.split("\n"):
        if len(line) <= limit or line.startswith("|"):
            out.append(line)
            continue
        chunk = ""
        for sent in re.split(r"(?<=[.!?])\s+", line):
            if chunk and len(chunk) + len(sent) + 1 > limit:
                out.append(chunk)
                chunk = sent
            else:
                chunk = f"{chunk} {sent}" if chunk else sent
        out.append(chunk)
    return "\n".join(out)


def outline(md):
    """Section headings with word counts, so a reader can confirm every section was read."""
    lines, secs, cur = md.splitlines(), [], ["(front matter)", 0, 1]
    for i, l in enumerate(lines, 1):
        if re.match(r"#{1,4} \S", l):
            secs.append(cur)
            cur = [l.lstrip("#").strip()[:70], 0, i]
        else:
            cur[1] += len(l.split())
    secs.append(cur)
    return [s for s in secs if s[1] or s[0] != "(front matter)"]


def fetch_fulltext(rec):
    """Writes <cache>/<id>.md and returns a status line plus the section outline.
    arXiv: HTML version (clean sections and tables). Otherwise: PDF via pdftotext in reading
    order with page markers; such files are flagged because tables/columns can be garbled."""
    os.makedirs(CACHE, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9.]+", "_", re.sub(r"^https?://", "", rec["id"])).strip("_")[-80:]
    md_path, pdf = os.path.join(CACHE, stem + ".md"), os.path.join(CACHE, stem + ".pdf")
    if not os.path.exists(md_path):
        md, source = None, None
        aid = re.match(r"arXiv:(\d{4}\.\d{4,5})$", rec["id"])
        if aid:
            try:
                req = urllib.request.Request(f"https://arxiv.org/html/{aid.group(1)}", headers={"User-Agent": UA})
                p = ArxivHTML()
                p.feed(urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "ignore"))
                text = re.sub(r"\n{3,}", "\n\n", "\n".join(p.out)).strip()
                if len(text.split()) > 1500:  # conversion failures yield a near-empty page
                    md, source = text, "arXiv HTML (tables and sections intact)"
            except Exception:
                pass
        if md is None:
            if not rec.get("pdf"):
                return "no full text: no HTML version and no PDF link"
            if os.path.isfile(rec["pdf"]):
                pdf = rec["pdf"]
            else:
                try:
                    data, _ = http_get(rec["pdf"], timeout=180)
                except Exception:
                    data = b""
                if data[:5] != b"%PDF-":
                    return "download did not return a PDF (blocked or paywalled? download it in a browser and pass the local path)"
                with open(pdf, "wb") as f:
                    f.write(data)
            pages = pdf_pages(pdf)
            if pages is None:
                return ("no PDF text extractor: install poppler (pdftotext) or `pip install pypdf`")
            md = pdf_headings("\n".join(f"\n<!-- page {i} -->\n{pg.strip()}" for i, pg in enumerate(pages, 1) if pg.strip()))
            source = "PDF text (check tables and two-column passages against the PDF)"
        header = (f"<!-- source: {source} | {rec.get('url', '')} -->\n"
                  f"# {rec.get('title', '')}\n\n")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(header + wrap_long_lines(md) + "\n")
    with open(md_path, encoding="utf-8", errors="ignore") as f:
        md = f.read()
    src = re.search(r"<!-- source: ([^|]+)", md)
    secs = outline(md)
    lines = [f"{md_path} ({len(md.split())} words, {md.count(chr(10)) + 1} lines; {src.group(1).strip() if src else ''})"]
    lines += [f"    L{s[2]:>5}  {s[1]:>5}w  {s[0]}" for s in secs if s[1] > 0][:60]
    return "\n".join(lines)


def search_arxiv(query, n):
    """Relevance-ranked arXiv search; returns IDs for the normal metadata path."""
    try:
        root = arxiv_api({"search_query": "all:" + query, "max_results": n, "sortBy": "relevance"})
    except Exception as e:
        print(f"warning: arXiv search failed ({e}); continuing with the other inputs", file=sys.stderr)
        return []
    ns = {"a": "http://www.w3.org/2005/Atom"}
    return [re.search(r"(\d{4}\.\d{4,5})", e.findtext("a:id", "", ns)).group(1)
            for e in root.findall("a:entry", ns) if re.search(r"\d{4}\.\d{4,5}", e.findtext("a:id", "", ns))]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("items", nargs="*")
    ap.add_argument("-f", "--file")
    ap.add_argument("--full", action="store_true", help="fetch full text as Markdown and print its section outline")
    ap.add_argument("--search", metavar="QUERY", help="add the top arXiv hits for QUERY (relevance-ranked)")
    ap.add_argument("-n", type=int, default=15, help="number of --search hits (default 15)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--max-abstract", type=int, default=0, help="truncate abstracts (0 = full)")
    a = ap.parse_args()
    # Papers contain math, Greek letters and symbols; never let a cp1252 console crash on them.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    items = list(a.items)
    if a.file:
        src = sys.stdin if a.file == "-" else open(a.file, encoding="utf-8")
        items += [l.strip() for l in src if l.strip() and not l.lstrip().startswith("#")]
    if a.search:
        items += search_arxiv(a.search, a.n)
    if not items:
        ap.error("give paper IDs or URLs, or --search QUERY")

    arxiv, pages, local = [], [], []
    for it in items:
        if it.lower().endswith(".pdf") and os.path.isfile(os.path.expanduser(it)):
            p = os.path.abspath(os.path.expanduser(it))
            title = pdf_title(p)
            local.append({"id": "local:" + os.path.basename(p)[:-4], "url": p, "pdf": p,
                          "title": title or os.path.basename(p), "venue": "local PDF"})
        elif m := ARXIV_RE.search(it):
            arxiv.append(m.group(1))
        elif m := ACL_RE.match(it):
            pages.append(f"https://aclanthology.org/{m.group(1)}/")
        else:
            pages.append(it)
    arxiv, pages = list(dict.fromkeys(arxiv)), list(dict.fromkeys(pages))

    recs = fetch_arxiv(arxiv) + fetch_pages(pages) + local

    # The same paper often exists on arXiv and in a venue (ACL etc.): keep one, note the venue.
    seen, merged = {}, []
    for r in recs:
        k = norm_title(r.get("title", "")) or r["id"]
        if k in seen:
            first = seen[k]
            if r.get("venue") and r["venue"] != "arXiv":
                first["also"] = first.get("also", []) + [f"{r['venue']} {r.get('url', '')}".strip()]
            continue
        seen[k] = r
        merged.append(r)

    for r in merged:
        if a.full and "error" not in r:
            r["fulltext"] = fetch_fulltext(r)
        if a.max_abstract and r.get("abstract"):
            r["abstract"] = r["abstract"][:a.max_abstract] + ("…" if len(r["abstract"]) > a.max_abstract else "")
        if a.json:
            print(json.dumps(r, ensure_ascii=False))
            continue
        if "error" in r:
            print(f"## ⚠ {r['id']}\n{r['error']}\n")
            continue
        au = r.get("authors", [])
        au_s = ", ".join(au[:4]) + (f" + {len(au) - 4} more" if len(au) > 4 else "")
        print(f"## {r['title']}\n{r['url']} · {r.get('date', '')} · {r.get('venue', '')}\n{au_s}")
        for x in r.get("also", []):
            print(f"Also: {x}")
        if r.get("fulltext"):
            print(f"Full text: {r['fulltext']}")
        print(f"\n{r.get('abstract', '')}\n")
    if not a.json:
        print(f"<!-- {len(merged)} papers ({len(recs) - len(merged)} duplicates merged) -->")


if __name__ == "__main__":
    main()
