"""
Literature search skill: PubMed + arXiv.
Returns structured results as markdown.
"""

from __future__ import annotations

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

    def to_md(self) -> str:
        return (
            f"**{self.title}** ({self.year})\n"
            f"Authors: {self.authors}\n"
            f"Source: {self.source} — {self.url}\n"
            f"> {self.abstract[:300]}{'...' if len(self.abstract) > 300 else ''}"
        )


def search_pubmed(query: str, max_results: int = 5) -> list[Paper]:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
    q = urllib.parse.quote(query)

    search_url = f"{base}/esearch.fcgi?db=pubmed&term={q}&retmax={max_results}&retmode=json"
    with urllib.request.urlopen(search_url, timeout=10) as r:
        import json
        data = json.loads(r.read())
    ids = data.get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []

    fetch_url = f"{base}/efetch.fcgi?db=pubmed&id={','.join(ids)}&retmode=xml"
    with urllib.request.urlopen(fetch_url, timeout=15) as r:
        xml_data = r.read()

    root = ET.fromstring(xml_data)
    papers: list[Paper] = []
    for article in root.iter("PubmedArticle"):
        title_el = article.find(".//ArticleTitle")
        title = title_el.text or "" if title_el is not None else ""

        abstract_el = article.find(".//AbstractText")
        abstract = abstract_el.text or "" if abstract_el is not None else ""

        year_el = article.find(".//PubDate/Year")
        year = year_el.text or "?" if year_el is not None else "?"

        pmid_el = article.find(".//PMID")
        pmid = pmid_el.text or "" if pmid_el is not None else ""

        authors = []
        for auth in list(article.iter("Author"))[:3]:
            last = auth.find("LastName")
            if last is not None and last.text:
                authors.append(last.text)
        author_str = ", ".join(authors) + (" et al." if len(authors) >= 3 else "")

        papers.append(Paper(
            title=title,
            authors=author_str,
            year=year,
            source="PubMed",
            abstract=abstract,
            url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        ))
    return papers


def search_arxiv(query: str, max_results: int = 5) -> list[Paper]:
    import urllib.parse, urllib.request
    q = urllib.parse.quote(query)
    url = (
        f"https://export.arxiv.org/api/query?search_query=all:{q}"
        f"&start=0&max_results={max_results}"
    )
    with urllib.request.urlopen(url, timeout=15) as r:
        xml_data = r.read()

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(xml_data)
    papers: list[Paper] = []

    for entry in root.findall("atom:entry", ns):
        title_el = entry.find("atom:title", ns)
        title = (title_el.text or "").replace("\n", " ").strip() if title_el is not None else ""

        summary_el = entry.find("atom:summary", ns)
        abstract = (summary_el.text or "").strip() if summary_el is not None else ""

        published_el = entry.find("atom:published", ns)
        year = (published_el.text or "")[:4] if published_el is not None else "?"

        link_el = entry.find("atom:id", ns)
        url_str = link_el.text or "" if link_el is not None else ""

        authors = []
        for auth in list(entry.findall("atom:author", ns))[:3]:
            name_el = auth.find("atom:name", ns)
            if name_el is not None and name_el.text:
                authors.append(name_el.text.split()[-1])
        author_str = ", ".join(authors) + (" et al." if len(authors) >= 3 else "")

        papers.append(Paper(
            title=title,
            authors=author_str,
            year=year,
            source="arXiv",
            abstract=abstract,
            url=url_str,
        ))
    return papers


def search(query: str, sources: list[str] | None = None, max_results: int = 5) -> str:
    """Search literature and return a markdown-formatted string."""
    sources = sources or ["pubmed", "arxiv"]
    results: list[Paper] = []

    if "pubmed" in sources:
        try:
            results += search_pubmed(query, max_results)
        except Exception as e:
            results_md = f"[PubMed error: {e}]\n"

    if "arxiv" in sources:
        try:
            results += search_arxiv(query, max_results)
        except Exception as e:
            results_md = f"[arXiv error: {e}]\n"

    if not results:
        return "No results found."

    return "\n\n---\n\n".join(p.to_md() for p in results)
