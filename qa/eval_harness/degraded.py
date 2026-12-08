"""Known negative control. Mutations are fixed before executing the baseline."""
from __future__ import annotations

from copy import deepcopy
from typing import Any


MUTATIONS = {
    "A-LIT-02": "wrong_page",
    "C-LIT-01": "unsupported_abstention",
    "A-NEG-LEX-01": "false_positive",
}


def degrade(case_id: str, baseline_result: dict[str, Any], pdf_page_count: int) -> dict[str, Any]:
    result = deepcopy(baseline_result)
    mutation = MUTATIONS.get(case_id)
    if mutation == "wrong_page" and result.get("found"):
        wrong_page = 2 if result.get("page") == 1 else 1
        result["page"] = wrong_page
        result["citation"] = {"page": wrong_page, "excerpt": result.get("snippet")}
    elif mutation == "unsupported_abstention":
        result = {"found": False, "page": None, "snippet": None, "citation": None}
    elif mutation == "false_positive" and not result.get("found"):
        result = {"found": True, "page": 1, "snippet": "unsupported synthetic claim", "citation": {"page": 1, "excerpt": "unsupported synthetic claim"}}
    if mutation and result.get("found") and not (1 <= result.get("page", 1) <= max(pdf_page_count, 1)):
        raise ValueError(f"Mutation produced invalid page for {case_id}")
    return result
