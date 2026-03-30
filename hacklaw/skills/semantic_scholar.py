"""
Semantic Scholar skill — richer than PubMed/arXiv alone.

Free API, no auth needed for basic search.
Returns papers with citation counts, abstracts, and DOI links.
"""
from __future__ import annotations

import urllib.parse
import urllib.request
import json
from dataclasses import dataclass


_BASE = "https://api.semanticscholar.org/graph/v1"
_FIELDS = "title,abstract,year,authors,citationCount,externalIds,url,openAccessPdf"


@dataclass
class S2Paper:
    title: str
    authors: str
    year: str
    citations: int
    abstract: str
    url: str
    pdf_url: str | None

    def to_md(self) -> str:
        pdf = f" · [PDF]({self.pdf_url})" if self.pdf_url else ""
        return (
            f"**{self.title}** ({self.year}) — {self.citations} citations{pdf}\n"
            f"Authors: {self.authors}\n"
            f"Link: {self.url}\n"
            f"> {self.abstract[:350]}{'...' if len(self.abstract) > 350 else ''}"
        )


def search(query: str, max_results: int = 8, min_year: int | None = None) -> list[S2Paper]:
    params = {
        "query": query,
        "limit": min(max_results * 2, 50),  # over-fetch, filter by year
        "fields": _FIELDS,
    }
    url = f"{_BASE}/paper/search?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "hackaton-claw/0.1"})

    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read())
    except Exception as e:
        return []

    papers: list[S2Paper] = []
    for item in data.get("data", []):
        year = item.get("year") or 0
        if min_year and year and year < min_year:
            continue

        authors = ", ".join(
            a.get("name", "").split()[-1] for a in (item.get("authors") or [])[:3]
        )
        if len(item.get("authors") or []) > 3:
            authors += " et al."

        pdf_url = None
        oap = item.get("openAccessPdf")
        if oap:
            pdf_url = oap.get("url")

        papers.append(S2Paper(
            title=item.get("title") or "",
            authors=authors,
            year=str(year) if year else "?",
            citations=item.get("citationCount") or 0,
            abstract=item.get("abstract") or "",
            url=item.get("url") or f"https://semanticscholar.org/paper/{item.get('paperId','')}",
            pdf_url=pdf_url,
        ))

        if len(papers) >= max_results:
            break

    # Sort by citation count descending
    papers.sort(key=lambda p: p.citations, reverse=True)
    return papers[:max_results]


def search_md(query: str, max_results: int = 8, min_year: int | None = None) -> str:
    papers = search(query, max_results, min_year)
    if not papers:
        return f"No results found on Semantic Scholar for: {query}"
    return f"**Semantic Scholar** — {len(papers)} results for: _{query}_\n\n" + \
           "\n\n---\n\n".join(p.to_md() for p in papers)


def get_paper(paper_id: str) -> S2Paper | None:
    """Fetch a single paper by Semantic Scholar ID or DOI (doi:10.xxx/yyy)."""
    url = f"{_BASE}/paper/{urllib.parse.quote(paper_id)}?fields={_FIELDS}"
    req = urllib.request.Request(url, headers={"User-Agent": "hackaton-claw/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            item = json.loads(r.read())
    except Exception:
        return None

    authors = ", ".join(
        a.get("name", "").split()[-1] for a in (item.get("authors") or [])[:3]
    )
    return S2Paper(
        title=item.get("title") or "",
        authors=authors,
        year=str(item.get("year") or "?"),
        citations=item.get("citationCount") or 0,
        abstract=item.get("abstract") or "",
        url=item.get("url") or "",
        pdf_url=(item.get("openAccessPdf") or {}).get("url"),
    )
