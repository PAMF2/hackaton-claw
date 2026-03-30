"""
Notion skill — read, search, and write to a shared Notion workspace.

Setup:
    1. Create an integration at https://www.notion.so/my-integrations
    2. Share the pages/databases you want to access with the integration
    3. Set NOTION_TOKEN in .env

Usage:
    from hacklaw.skills.notion import NotionClient
    n = NotionClient()
    n.append_result("My Research Page", "## Findings\n\n- Finding 1")
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


def _client():
    try:
        from notion_client import Client  # type: ignore
    except ImportError as e:
        raise ImportError("Run: pip install notion-client") from e
    token = os.environ.get("NOTION_TOKEN")
    if not token:
        raise RuntimeError("NOTION_TOKEN not set in environment.")
    return Client(auth=token)


# --------------------------------------------------------------------------- #
# Data types                                                                    #
# --------------------------------------------------------------------------- #

@dataclass
class NotionPage:
    id: str
    title: str
    url: str
    last_edited: str

    def __str__(self) -> str:
        return f"[{self.title}]({self.url})  (id: {self.id[:8]}...)"


# --------------------------------------------------------------------------- #
# Core operations                                                               #
# --------------------------------------------------------------------------- #

def search_pages(query: str, max_results: int = 10) -> list[NotionPage]:
    """Search pages and databases in the workspace."""
    notion = _client()
    resp = notion.search(query=query, page_size=max_results)
    pages = []
    for result in resp.get("results", []):
        title = _extract_title(result)
        pages.append(NotionPage(
            id=result["id"],
            title=title,
            url=result.get("url", ""),
            last_edited=result.get("last_edited_time", ""),
        ))
    return pages


def get_page_content(page_id: str) -> str:
    """Return all blocks of a page as plain text."""
    notion = _client()
    blocks = []
    cursor = None
    while True:
        resp = notion.blocks.children.list(block_id=page_id, start_cursor=cursor)
        blocks.extend(resp.get("results", []))
        if not resp.get("has_more"):
            break
        cursor = resp.get("next_cursor")

    lines = []
    for block in blocks:
        text = _block_to_text(block)
        if text:
            lines.append(text)
    return "\n".join(lines)


def create_page(parent_page_id: str, title: str, markdown_content: str = "") -> NotionPage:
    """Create a new page under parent_page_id."""
    notion = _client()
    children = _markdown_to_blocks(markdown_content) if markdown_content else []
    resp = notion.pages.create(
        parent={"type": "page_id", "page_id": parent_page_id},
        properties={"title": {"title": [{"type": "text", "text": {"content": title}}]}},
        children=children,
    )
    return NotionPage(
        id=resp["id"],
        title=title,
        url=resp.get("url", ""),
        last_edited=resp.get("last_edited_time", ""),
    )


def append_to_page(page_id: str, markdown_content: str) -> None:
    """Append markdown content as blocks to an existing page."""
    notion = _client()
    blocks = _markdown_to_blocks(markdown_content)
    if blocks:
        notion.blocks.children.append(block_id=page_id, children=blocks)


def create_in_database(database_id: str, properties: dict[str, Any]) -> str:
    """Create a new entry in a database. Returns the new page ID."""
    notion = _client()
    resp = notion.pages.create(
        parent={"type": "database_id", "database_id": database_id},
        properties=properties,
    )
    return resp["id"]


# --------------------------------------------------------------------------- #
# High-level helper: save analysis results                                      #
# --------------------------------------------------------------------------- #

class NotionClient:
    """Convenience wrapper for common hacklaw→Notion workflows."""

    def __init__(self):
        # Verify token on init
        _client()

    def find_page(self, title_query: str) -> NotionPage | None:
        results = search_pages(title_query, max_results=5)
        if not results:
            return None
        # Return best match (first result)
        return results[0]

    def append_result(self, page_title_or_id: str, content: str) -> None:
        """Find a page by title (or use an ID directly) and append content."""
        # Check if it looks like a Notion ID
        clean = page_title_or_id.replace("-", "")
        if len(clean) == 32 and all(c in "0123456789abcdef" for c in clean.lower()):
            page_id = page_title_or_id
        else:
            page = self.find_page(page_title_or_id)
            if not page:
                raise ValueError(f"Page not found: {page_title_or_id!r}")
            page_id = page.id
        append_to_page(page_id, content)
        print(f"[notion] Appended to page {page_id[:8]}...")

    def save_run(self, parent_title_or_id: str, run_title: str, summary: str) -> NotionPage:
        """Create a new subpage with a run summary."""
        clean = parent_title_or_id.replace("-", "")
        if len(clean) == 32 and all(c in "0123456789abcdef" for c in clean.lower()):
            parent_id = parent_title_or_id
        else:
            page = self.find_page(parent_title_or_id)
            if not page:
                raise ValueError(f"Parent page not found: {parent_title_or_id!r}")
            parent_id = page.id
        new_page = create_page(parent_id, run_title, summary)
        print(f"[notion] Created page: {new_page.url}")
        return new_page


# --------------------------------------------------------------------------- #
# Markdown → Notion blocks converter                                            #
# --------------------------------------------------------------------------- #

def _markdown_to_blocks(md: str) -> list[dict]:
    """Convert simple markdown to Notion block objects."""
    blocks = []
    for line in md.splitlines():
        if line.startswith("# "):
            blocks.append(_heading(line[2:].strip(), 1))
        elif line.startswith("## "):
            blocks.append(_heading(line[3:].strip(), 2))
        elif line.startswith("### "):
            blocks.append(_heading(line[4:].strip(), 3))
        elif line.startswith("- ") or line.startswith("* "):
            blocks.append(_bullet(line[2:].strip()))
        elif line.startswith("```"):
            pass  # skip fences; inline code handled below
        elif line.strip() == "":
            blocks.append(_paragraph(""))
        else:
            blocks.append(_paragraph(line))
    return blocks


def _rich_text(text: str) -> list[dict]:
    return [{"type": "text", "text": {"content": text[:2000]}}]


def _heading(text: str, level: int) -> dict:
    key = f"heading_{level}"
    return {key: {"rich_text": _rich_text(text)}, "type": key, "object": "block"}


def _bullet(text: str) -> dict:
    return {
        "type": "bulleted_list_item",
        "object": "block",
        "bulleted_list_item": {"rich_text": _rich_text(text)},
    }


def _paragraph(text: str) -> dict:
    return {
        "type": "paragraph",
        "object": "block",
        "paragraph": {"rich_text": _rich_text(text) if text else []},
    }


# --------------------------------------------------------------------------- #
# Block → text helpers                                                          #
# --------------------------------------------------------------------------- #

def _extract_title(result: dict) -> str:
    props = result.get("properties", {})
    for key in ("title", "Name", "Title"):
        if key in props:
            rich = props[key].get("title", [])
            return "".join(t.get("plain_text", "") for t in rich)
    return result.get("id", "?")


def _block_to_text(block: dict) -> str:
    btype = block.get("type", "")
    data = block.get(btype, {})
    rich = data.get("rich_text", [])
    text = "".join(t.get("plain_text", "") for t in rich)
    prefixes = {"heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "bulleted_list_item": "- "}
    return prefixes.get(btype, "") + text
