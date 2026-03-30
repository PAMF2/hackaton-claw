"""
Literature search: PubMed + arXiv + Semantic Scholar (unified interface).
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass


@dataclass
class Paper:
    title: str
    authors: str
    year: str
    source: str
    abstract: str
    url: str
    citations: int = 0
    pdf_url: str | None = None

    def to_md(self) -> str:
        cite = f" · {self.citations} citations" if self.citations else ""
        pdf = f" · [PDF]({self.pdf_url})" if self.pdf_url else ""
        return (
            f"**{self.title}** ({self.year}){cite}{pdf}\n"
            f"Authors: {self.authors} · Source: {self.source}\n"
            f"Link: {self.url}\n"
            f"> {self.abstract[:350]}{'...' if len(self.abstract) > 350 else ''}"
        )


# ── PubMed ─────────────────────────────────────────────────────────────────

def search_pubmed(query: str, max_results: int = 5) -> list[Paper]:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    q = urllib.parse.quote(query)
    search_url = f"{base}/esearch.fcgi?db=pubmed&term={q}&retmax={max_results}&retmode=json"
    try:
        with urllib.request.urlopen(search_url, timeout=10) as r:
            ids = json.loads(r.read()).get("esearchresult", {}).get("idlist", [])
        if not ids:
            return []
        fetch_url = f"{base}/efetch.fcgi?db=pubmed&id={','.join(ids)}&retmode=xml"
        with urllib.request.urlopen(fetch_url, timeout=15) as r:
            root = ET.fromstring(r.read())
    except Exception:
        return []

    papers: list[Paper] = []
    for article in root.iter("PubmedArticle"):
        title_el = article.find(".//ArticleTitle")
        abstract_el = article.find(".//AbstractText")
        year_el = article.find(".//PubDate/Year")
        pmid_el = article.find(".//PMID")
        title = (title_el.text or "") if title_el is not None else ""
        abstract = (abstract_el.text or "") if abstract_el is not None else ""
        year = (year_el.text or "?") if year_el is not None else "?"
        pmid = (pmid_el.text or "") if pmid_el is not None else ""
        authors = [a.find("LastName").text for a in list(article.iter("Author"))[:3]
                   if a.find("LastName") is not None]
        papers.append(Paper(
            title=title, authors=", ".join(authors) + (" et al." if len(authors) >= 3 else ""),
            year=year, source="PubMed", abstract=abstract,
            url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        ))
    return papers


# ── arXiv ──────────────────────────────────────────────────────────────────

def search_arxiv(query: str, max_results: int = 5) -> list[Paper]:
    q = urllib.parse.quote(query)
    url = f"https://export.arxiv.org/api/query?search_query=all:{q}&start=0&max_results={max_results}"
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            root = ET.fromstring(r.read())
    except Exception:
        return []

    papers: list[Paper] = []
    for entry in root.findall("atom:entry", ns):
        def _t(tag: str) -> str:
            el = entry.find(tag, ns)
            return (el.text or "").strip() if el is not None else ""

        authors = [a.find("atom:name", ns).text.split()[-1]
                   for a in list(entry.findall("atom:author", ns))[:3]
                   if a.find("atom:name", ns) is not None]
        pdf_link = None
        for link in entry.findall("atom:link", ns):
            if link.get("title") == "pdf":
                pdf_link = link.get("href")
        papers.append(Paper(
            title=_t("atom:title").replace("\n", " "),
            authors=", ".join(authors) + (" et al." if len(authors) >= 3 else ""),
            year=_t("atom:published")[:4],
            source="arXiv",
            abstract=_t("atom:summary"),
            url=_t("atom:id"),
            pdf_url=pdf_link,
        ))
    return papers


# ── Semantic Scholar ───────────────────────────────────────────────────────

def search_semantic_scholar(query: str, max_results: int = 5) -> list[Paper]:
    from hacklaw.skills.semantic_scholar import search as s2_search
    s2_papers = s2_search(query, max_results)
    return [
        Paper(
            title=p.title, authors=p.authors, year=p.year,
            source="Semantic Scholar", abstract=p.abstract,
            url=p.url, citations=p.citations, pdf_url=p.pdf_url,
        )
        for p in s2_papers
    ]


# ── Unified search ─────────────────────────────────────────────────────────

def search(
    query: str,
    sources: list[str] | None = None,
    max_results: int = 5,
) -> str:
    sources = sources or ["semantic_scholar", "pubmed", "arxiv"]
    all_papers: list[Paper] = []
    errors: list[str] = []

    dispatchers = {
        "pubmed": search_pubmed,
        "arxiv": search_arxiv,
        "semantic_scholar": search_semantic_scholar,
    }
    for src in sources:
        fn = dispatchers.get(src)
        if not fn:
            continue
        try:
            all_papers += fn(query, max_results)
        except Exception as e:
            errors.append(f"[{src} error: {e}]")

    if not all_papers:
        return "No results found.\n" + "\n".join(errors)

    # Deduplicate by title similarity
    seen: set[str] = set()
    unique: list[Paper] = []
    for p in all_papers:
        key = p.title.lower()[:60]
        if key not in seen:
            seen.add(key)
            unique.append(p)

    return "\n\n---\n\n".join(p.to_md() for p in unique[:max_results * len(sources)])
