"""
Demo: use the literature skill directly (no agent loop).
"""

import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from hacklaw.skills.literature import search

query = "retinal OCT biomarkers diabetic macular edema deep learning"
print(f"Searching: {query}\n")
print(search(query, sources=["pubmed", "arxiv"], max_results=3))
