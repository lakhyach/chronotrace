"""Small provider-backed agent application used by the ChronoTrace benchmark."""

from __future__ import annotations

import json
from typing import Any

from agents import Agent
from agents.decorators import tool


INVENTORY_REQUEST = "Check the available stock for SKU CT-42 and report the quantity."
EXPECTED_SKU = "CT-42"
EXPECTED_QUANTITY = 17


@tool
def lookup_inventory(sku: str) -> str:
    """Look up a synthetic, deterministic inventory record for a SKU."""
    if sku != EXPECTED_SKU:
        return json.dumps({"sku": sku, "available": 0})
    return json.dumps({"sku": EXPECTED_SKU, "available": EXPECTED_QUANTITY})


def create_inventory_agent(model: Any) -> Agent:
    """Build the same inventory workflow for live and scripted model clients."""
    return Agent(
        name="ChronoTrace inventory support",
        instructions=(
            "Use the inventory lookup tool for stock questions. "
            "Report the SKU and available quantity from its result."
        ),
        model=model,
        tools=[lookup_inventory],
    )
