"""
BOQProcessor.py
===============
Parses LLM-extracted BOQ markdown text into structured items,
normalizes product names into categories using Gemini API,
groups variants under each category, and provides formatters for
display.

Hybrid Pipeline:
    Gemini raw text
        → _openai_clean_boq_table()        # OpenAI gpt-4o-mini: clean + standardise
        → parse_boq_table()                # extract rows from markdown tables
        → _validate_boq_items()            # remove blank/header/duplicate rows
        → auto_classify_items()            # Gemini API to classify items
        → group_boq_items()                # {category: [variants...]}
        → format_grouped_boq_markdown()    # display-ready markdown
"""

import os
import re
import json
from collections import defaultdict
from typing import Optional

# Seed categories — loose reference only. Gemini may deviate and create new ones.
SEED_CATEGORIES = [
    "Outdoor Unit",
    "VRF/VRV Indoor Unit",
    "Chiller",
    "Cooling Tower",
    "Air Handling Unit (AHU)",
    "Fan Coil Unit (FCU)",
    "Precision AC Unit",
    "Split / Package AC Unit",
    "Ventilation Fan",
    "Air Distribution (Diffusers/Grilles)",
    "Ductwork",
    "Damper",
    "Pump",
    "Piping",
    "Valve",
    "Insulation",
    "VFD / Variable Speed Drive",
    "Electrical Panel",
    "BMS / Controls",
    "Fire & Safety System",
    "Civil / Structural Work",
    "Testing & Commissioning",
]

# Keyword map for emergency fallback only (no Gemini available).
_SEED_KEYWORDS = {
    "Outdoor Unit": ["outdoor", "odu", "condensing", "condenser"],
    "VRF/VRV Indoor Unit": ["indoor", "idu", "vrv", "vrf", "cassette", "wall mount",
                             "ducted", "ceiling", "floor mount", "console"],
    "Chiller": ["chiller", "scroll", "screw", "centrifugal", "absorption"],
    "Cooling Tower": ["cooling tower", "ct "],
    "Air Handling Unit (AHU)": ["ahu", "air handling", "air handler"],
    "Fan Coil Unit (FCU)": ["fcu", "fan coil"],
    "Precision AC Unit": ["precision", "pac", "crac", "close control", "in-row"],
    "Split / Package AC Unit": ["split", "package", "packaged", "dx unit"],
    "Ventilation Fan": ["exhaust fan", "supply fan", "ventilation fan", "axial fan",
                        "centrifugal fan", "inline fan", "jet fan", "makeup air",
                        "erv", "hrv", "kitchen hood", "pressurization", "smoke extract"],
    "Air Distribution (Diffusers/Grilles)": ["diffuser", "grille", "register",
                                              "jet diffuser", "swirl diffuser",
                                              "linear diffuser", "linear grill"],
    "Ductwork": ["duct", "ductwork", "gi duct", "flex duct", "spiral duct",
                 "rectangular duct", "circular duct", "canvas connection"],
    "Damper": ["damper", "vcd", "fsd", "bfd", "volume control"],
    "Pump": ["pump", "cwp", "chilled water pump", "condenser water pump", "booster"],
    "Piping": ["pipe", "piping", "gi pipe", "cpvc", "copper tube", "copper pipe",
               "refrigerant pipe", "drain pipe", "drain piping"],
    "Valve": ["valve", "ball valve", "butterfly", "gate valve", "globe valve",
              "check valve", "balancing", "prv", "control valve"],
    "Insulation": ["insulation", "armaflex", "rockwool", "glass wool", "thermal",
                   "nitrile rubber", "elastomeric", "underdeck insulation"],
    "VFD / Variable Speed Drive": ["vfd", "vsd", "variable frequency",
                                    "variable speed", "inverter drive"],
    "Electrical Panel": ["panel", "mcc", "mcb", "distribution board", "starter",
                         "rccb", "cable tray", "cable", "power cable", "control cable"],
    "BMS / Controls": ["bms", "building management", "ddc", "controller",
                       "sensor", "thermostat", "co2 sensor"],
    "Fire & Safety System": ["fire", "suppression", "sprinkler", "fm200",
                              "novec", "smoke detector", "fire alarm"],
    "Civil / Structural Work": ["civil", "structural", "rcc", "foundation",
                                 "masonry", "grouting", "steel structure",
                                 "iron work", "ms iron", "dismantling", "exhaust hood"],
    "Testing & Commissioning": ["testing", "commissioning", "balancing", "tab", "t&c"],
}


def _get_gemini_classifier():
    """Get or create a Gemini model instance for classification."""
    try:
        from LLMUtils.LLMConfigs import GeminiConfig, GeminiChatModel, api_key

        if not api_key:
            print("[BOQProcessor] No API key available for Gemini classification")
            return None

        config = GeminiConfig(
            chat_model_name="gemini-3-flash-preview",
            embedding_model_name="sentence-transformers/all-MiniLM-L6-v2",
            temperature=0.1,
            top_p=0.8,
            top_k=32,
            max_output_tokens=2048,
            generation_max_tokens=2048,
            api_key=api_key
        )
        return GeminiChatModel(config)
    except Exception as e:
        print(f"[BOQProcessor] Error initializing Gemini classifier: {e}")
        return None


def auto_classify_items(items: list[dict], llm_model=None) -> list[dict]:
    """
    Dynamically derive trade categories from the BOQ items using Gemini,
    then classify each item. No "Miscellaneous" or "Other" allowed.
    """
    if not items:
        return items

    items_needing_classification = [
        item for item in items if not item.get("trade_category")
    ]

    if not items_needing_classification:
        return items

    product_to_sample = {}
    for item in items_needing_classification:
        product = item.get("product", "")
        if product and product not in product_to_sample:
            product_to_sample[product] = item

    unique_products = list(product_to_sample.keys())

    if llm_model is None:
        llm_model = _get_gemini_classifier()

    if llm_model is None or llm_model.chat is None:
        print("[BOQProcessor] Gemini unavailable — using keyword fallback classification")
        return _keyword_fallback_classification(items)

    # Phase 1: Category Discovery
    product_cards = []
    for i, product in enumerate(unique_products):
        item = product_to_sample[product]
        description = (item.get("description") or "")[:200]
        product_cards.append({
            "index": i,
            "product": product,
            "description": description
        })

    products_json = json.dumps(product_cards, indent=2)
    seed_list = ", ".join(SEED_CATEGORIES)

    phase1_prompt = f"""You are an HVAC/tender trade classification expert.

A Bill of Quantities contains products that must be grouped into meaningful
trade/equipment categories.

STEP 1 — CATEGORY DISCOVERY
Look at every unique product below and decide what categories make sense.
Use seed categories as a loose reference, but INVENT new categories if needed.
Rules:
  - Category name: 2–6 words max, specific
  - Do NOT use "Miscellaneous", "Other", or any catch-all name
  - Do NOT create categories like "Project Section Headers", "Section Headers", "Preliminaries", "General Items", "Project Overheads" — these are NOT valid trade categories
  - If a product name is just a number (e.g. "1.0", "2.0") or a section heading, SKIP it entirely and do NOT assign it a category
  - Cables/wires → "Electrical Cabling" or "Power Cables"
  - Drain pipes → "Drain Piping" (not "Piping" if distinct)
  - Exhaust hoods → "Civil / Structural Work" or "Kitchen Equipment"
  - Iron supports → "Structural Steel Hardware"

STEP 2 — ASSIGN ITEMS
For each product, pick ONE category from your discovered list.

PRODUCTS:
{products_json}

SEED CATEGORIES (you may use some or none):
{seed_list}

OUTPUT FORMAT — JSON array only, no other text:
[
  {{"index": 0, "trade_category": "Outdoor Unit"}},
  {{"index": 1, "trade_category": "Electrical Cabling"}},
  ...
]"""

    try:
        response = llm_model.chat.send_message(phase1_prompt)
        response_text = response.text
        json_match = re.search(r'\[.*\]', response_text, re.DOTALL)
        classification_results = json.loads(
            json_match.group() if json_match else response_text
        )

        phase1_map = {}
        for result in classification_results:
            idx = result.get("index")
            if idx is not None and idx < len(unique_products):
                cat = result.get("trade_category", "")
                if cat.lower() not in ("miscellaneous", "other", "misc", ""):
                    phase1_map[unique_products[idx]] = cat

        discovered_categories = sorted(set(phase1_map.values()))

    except Exception as e:
        print(f"[BOQProcessor] Phase 1 Gemini failed: {e}")
        phase1_map = {}
        discovered_categories = []

    # Phase 2: Definitive per-item classification
    items = _phase2_classify_all(items, discovered_categories, llm_model)

    used_categories = sorted(set(
        item.get("trade_category") for item in items if item.get("trade_category")
    ))
    print(f"[BOQProcessor] Gemini classified {len(items)} items into "
          f"{len(used_categories)} categories: {used_categories}")
    return items


def _phase2_classify_all(
    items: list[dict],
    reference_categories: list,
    llm_model
) -> list[dict]:
    """
    Definitive Gemini classification with full product name + description context.
    No Miscellaneous/Other allowed.
    """
    item_cards = []
    for i, item in enumerate(items):
        if item.get("trade_category"):
            continue
        item_cards.append({
            "index": i,
            "product": item.get("product", ""),
            "description": (item.get("description") or "")[:200]
        })

    if not item_cards:
        return items

    items_json = json.dumps(item_cards, indent=2)
    ref_str = ", ".join(reference_categories) if reference_categories else "none yet"

    prompt = f"""You are an HVAC/tender trade classification expert.

Classify each BOQ item into a trade/equipment category.
Rules:
  - Category names: 2–6 words, specific
  - NEVER use "Miscellaneous", "Other", "Misc" or leave blank
  - For cables/wires → "Electrical Cabling" or "Power Cables"
  - For piping/pipe → "Piping" or more specific like "Drain Piping"
  - For exhaust hoods, iron works → "Civil / Structural Work"
  - For cable trays → "Electrical Cabling"
  - For bird screens, linear grills → "Air Distribution (Diffusers/Grilles)"
  - For canvas connections → "Ductwork"
  - For RCCB/MCB → "Electrical Panel"

REFERENCE CATEGORIES:
{ref_str}

BOQ ITEMS:
{items_json}

OUTPUT FORMAT — JSON array only:
[
  {{"index": 0, "trade_category": "Outdoor Unit"}},
  {{"index": 1, "trade_category": "Electrical Cabling"}}
]"""

    try:
        response = llm_model.chat.send_message(prompt)
        response_text = response.text
        json_match = re.search(r'\[.*\]', response_text, re.DOTALL)
        results = json.loads(
            json_match.group() if json_match else response_text
        )

        idx_cat_map = {}
        for r in results:
            idx = r.get("index")
            cat = r.get("trade_category", "")
            if idx is not None and cat.lower() not in ("miscellaneous", "other", "misc", ""):
                idx_cat_map[idx] = cat

        for i, item in enumerate(items):
            if not item.get("trade_category") and i in idx_cat_map:
                item["trade_category"] = idx_cat_map[i]

        # Safety net for items Gemini didn't return
        for item in items:
            if not item.get("trade_category"):
                inferred = _infer_category_from_text(
                    item.get("product", ""), item.get("description", "")
                )
                item["trade_category"] = inferred if inferred else "General Equipment"

        return items

    except Exception as e:
        print(f"[BOQProcessor] Phase 2 Gemini failed: {e}")
        return _keyword_fallback_classification(items)


def _keyword_fallback_classification(items: list[dict]) -> list[dict]:
    """
    Keyword-based classification used only when Gemini is unavailable.
    Uses _SEED_KEYWORDS to assign items to seed categories.
    """
    name_to_category = {}
    for cat, keywords in _SEED_KEYWORDS.items():
        for kw in keywords:
            name_to_category[kw.strip()] = cat

    category_counts = defaultdict(int)
    for item in items:
        product = item.get("product", "")
        description = item.get("description", "")
        combined = f"{product} {description}".lower().strip()
        assigned = None

        for kw, cat in name_to_category.items():
            try:
                if re.search(rf"\b{re.escape(kw)}\b", combined):
                    assigned = cat
                    break
            except re.error:
                if kw in combined:
                    assigned = cat
                    break

        if assigned is None:
            assigned = _infer_category_from_text(product, description)
            if assigned is None:
                assigned = "General Equipment"

        item["trade_category"] = assigned
        category_counts[assigned] += 1

    print(f"[BOQProcessor] Keyword fallback: {dict(category_counts)}")
    return items


def normalize_product(product_name: str) -> str:
    """Legacy function — use auto_classify_items() for Gemini-based classification."""
    name_lower = product_name.lower().strip()
    for kw, cat in _build_keyword_map().items():
        try:
            if re.search(rf"\b{re.escape(kw)}\b", name_lower):
                return cat
        except re.error:
            if kw in name_lower:
                return cat
    inferred = _infer_category_from_text(product_name, "")
    return inferred if inferred else "General Equipment"


def _build_keyword_map() -> dict:
    m = {}
    for cat, keywords in _SEED_KEYWORDS.items():
        for kw in keywords:
            m[kw.strip()] = cat
    return m


def _infer_category_from_text(product: str, description: str) -> Optional[str]:
    """
    Heuristic inference for trade category from product name and description.
    Used as a safety net when LLM/Gemini is unavailable or produces no assignment.
    """
    txt = f"{product or ''} {description or ''}".lower()

    if any(k in txt for k in ("cpvc", "drain pipe", "drain piping")):
        return "Drain Piping"
    if any(k in txt for k in ("pipe", "piping", "copper tube", "refrigerant pipe")):
        return "Piping"
    if any(k in txt for k in ("duct", "ductwork", "gi duct", "canvas connection")):
        return "Ductwork"
    if any(k in txt for k in ("cable", "cables", "wiring", "power cable",
                               "armoured cable", "xlpe", "cable tray", "rccb", "mcb")):
        return "Electrical Cabling"
    if any(k in txt for k in ("civil", "foundation", "rcc", "grouting",
                               "masonry", "concrete", "iron work", "exhaust hood",
                               "dismantling", "ms iron")):
        return "Civil / Structural Work"
    if any(k in txt for k in ("valve", "butterfly", "gate valve",
                               "globe valve", "check valve")):
        return "Valve"
    if any(k in txt for k in ("insulation", "armaflex", "rockwool",
                               "glass wool", "nitrile rubber", "underdeck")):
        return "Insulation"
    if any(k in txt for k in ("diffuser", "grille", "linear grill", "bird screen")):
        return "Air Distribution (Diffusers/Grilles)"
    if any(k in txt for k in ("exhaust fan", "supply fan", "ventilation fan",
                               "inline fan", "axial fan")):
        return "Ventilation Fan"
    return None


# =====================================================================
# SECTION 2: BOQ MARKDOWN TABLE PARSER
# =====================================================================

def parse_boq_table(raw_text: str) -> list[dict]:
    """
    Parse markdown tables from LLM BOQ output into a list of dicts.
    Each dict has keys: sno, product, description, unit, quantity, rate, amount, boq_class
    boq_class is inferred from table heading context.
    
    IMPROVED: More flexible parsing with better header detection and fallback extraction.
    """
    items = []

    if not raw_text or not raw_text.strip():
        print("[BOQProcessor] Empty raw_text input")
        return items

    lines = raw_text.splitlines()
    current_class = "A Class"
    header_cols = []
    in_table = False
    
    # Debug: count lines with pipes
    pipe_lines = [l for l in lines if "|" in l]
    print(f"[BOQProcessor] Raw text length: {len(raw_text)} chars, {len(lines)} lines, {len(pipe_lines)} pipe-separated lines")

    for line_idx, line in enumerate(lines):
        stripped = line.strip()

        # Update class detection
        line_lower = stripped.lower()
        if "b class" in line_lower or "non-engineering" in line_lower:
            current_class = "B Class"
            in_table = False  # Reset table when we hit a new section
            header_cols = []
        elif "a class" in line_lower or "engineering long-lead" in line_lower:
            current_class = "A Class"
            in_table = False  # Reset table when we hit a new section
            header_cols = []

        # Check for table data lines (must contain pipes)
        if "|" not in stripped:
            # End of table zone when no pipes
            if in_table and header_cols:
                in_table = False
                header_cols = []
            continue

        # Skip separator and header marker lines
        if stripped.startswith("| -") or stripped.startswith("|--") or \
           stripped.startswith("| :") or stripped.startswith("|:"):
            continue

        # Extract cells from pipe-separated line
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        cells = [c for c in cells if c]  # Remove empty cells

        if not cells:
            continue

        # Check if this is a separator row (all dashes/colons)
        if all(re.match(r'^[-:]+$', c.replace(" ", "")) for c in cells):
            continue

        # Check if this should be a header row (only if not already in table)
        header_keywords = {"s.no", "sno", "no.", "sl.no", "sl no", "sr.no",
                            "sr no", "product", "material", "materials",
                            "description", "unit", "uom", "qty", "quantity",
                            "rate", "amount", "section", "trade",
                            "product/material name", "product name",
                            "item", "item name", "items", "name",
                            "specification", "specifications",
                            "total", "sub total", "grand total"}
        
        # Normalize cells for comparison
        cell_lowers = [c.lower().strip("./ *:") for c in cells]
        
        # Count how many cells match header keywords
        header_match_count = 0
        for cell_lower in cell_lowers:
            # Check if cell matches or contains a header keyword
            for keyword in header_keywords:
                # Only match if cell is related to keyword (exact or keyword is substring of cell)
                if cell_lower == keyword or keyword in cell_lower:
                    header_match_count += 1
                    break
        
        # Determine if this is a header row
        # Must have HIGH confidence: at least 40% of cells are header keywords
        # AND first cell should NOT be a number (data typically starts with S.No)
        is_header = (header_match_count >= max(2, len(cells) * 0.4))
        
        # Don't treat data rows as headers
        if is_header and cells and len(cells) > 0:
            first_cell = cells[0].strip()
            # If first cell is JUST a number and not a header keyword text, this is data
            if re.match(r'^\d+$', first_cell):
                is_header = False

        if is_header:
            # This is a header row
            header_cols = [c.lower().strip("./ *:") for c in cells]
            in_table = True
            print(f"[BOQProcessor] Found header row at line {line_idx}: {header_cols[:3]}...")
            continue

        # If not in a table or no header_cols defined, this is data but we have no structure to parse it
        if not in_table or not header_cols:
            continue

        # Minimum requirement: must have cells
        if len(cells) < 1:
            continue

        # Pad cells to match header count
        while len(cells) < len(header_cols):
            cells.append("")
        cells = cells[:len(header_cols)]

        # Create row dictionary
        row = dict(zip(header_cols, cells))

        # Extract product field (try multiple variations)
        product_val = (
            row.get("product/material name") or
            row.get("product name") or
            row.get("product") or
            row.get("material") or
            row.get("materials/products") or
            row.get("equipment/material") or
            row.get("item name") or
            row.get("item") or
            row.get("description") or
            row.get("section/trade") or
            row.get("section") or
            row.get("trade") or
            ""
        ).strip()

        # Skip empty/invalid products
        if not product_val or product_val.lower() in (
            "-", "—", "–", "**total**", "total", "n/a", "nil"
        ):
            continue
            
        # Filter out section headers that sneaked in as products (e.g. "1.0", "2.1", "1")
        if re.match(r'^[\d\.]+$', product_val):
            continue

        # Build item
        item = {
            "sno":         _get(row, ["s.no", "sno", "sr no", "sr.no", "no"]),
            "product":     product_val,
            "description": _get(row, ["description", "desc"]),
            "unit":        _get(row, ["unit", "uom"]),
            "quantity":    _get(row, ["quantity", "qty", "count", "qty."]),
            "rate":        _get(row, ["rate"]),
            "amount":      _get(row, ["amount", "total"]),
            "boq_class":   current_class,
        }
        
        items.append(item)

    print(f"[BOQProcessor] Parsed {len(items)} BOQ items from raw text")
    
    # If we parsed 0 items, try emergency fallback parsing
    if len(items) == 0 and len(pipe_lines) > 0:
        print(f"[BOQProcessor] WARNING: 0 items parsed despite {len(pipe_lines)} pipe lines. Trying fallback extraction...")
        items = _parse_boq_fallback(raw_text)
        print(f"[BOQProcessor] Fallback extraction yielded {len(items)} items")
    
    return items


def _parse_boq_fallback(raw_text: str) -> list[dict]:
    """
    Fallback BOQ extraction when standard markdown table parsing fails.
    Attempts to extract product information from pipe-separated data regardless of format.
    Ensures all items have proper structure with required fields.
    """
    items = []
    lines = raw_text.splitlines()
    current_class = "A Class"
    
    for line in lines:
        stripped = line.strip()
        
        # Update class detection
        line_lower = stripped.lower()
        if "b class" in line_lower or "non-engineering" in line_lower:
            current_class = "B Class"
        elif "a class" in line_lower or "engineering long-lead" in line_lower:
            current_class = "A Class"
        
        # Skip non-data lines
        if "|" not in stripped or len(stripped) < 10:
            continue
        
        # Skip separator lines (all dashes/colons)
        if all(c in "|- :" for c in stripped.replace(" ", "")):
            continue
        
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        cells = [c for c in cells if c.strip()]
        
        if len(cells) < 2:
            continue
        
        # Skip if looks like a header (contains keywords in majority of cells)
        header_keywords = {"s.no", "sno", "product", "description", "unit", "quantity", 
                          "qty", "rate", "amount", "sr.no", "material", "name"}
        keyword_count = sum(1 for cell in cells 
                           if any(kw in cell.lower() for kw in header_keywords))
        if keyword_count > len(cells) * 0.5:
            continue
        
        # Try to extract product from first or second non-numeric cell
        product_val = ""
        sno_val = ""
        
        # First cell might be S.No
        if re.match(r'^\d+$', cells[0].strip()):
            sno_val = cells[0]
            # Product is likely in second cell
            if len(cells) > 1:
                product_val = cells[1]
        else:
            # First cell is product
            product_val = cells[0]
        
        if not product_val or len(product_val) < 2:
            continue
        
        # Build item with whatever structure we have
        item = {
            "sno":         sno_val,
            "product":     product_val,
            "description": cells[2] if len(cells) > 2 else "",
            "unit":        cells[3] if len(cells) > 3 else "",
            "quantity":    cells[4] if len(cells) > 4 else "",
            "rate":        cells[5] if len(cells) > 5 else "",
            "amount":      cells[6] if len(cells) > 6 else "",
            "boq_class":   current_class,
        }
        
        items.append(item)
    
    return items


def _get(row: dict, keys: list, default: str = "") -> str:
    for k in keys:
        for rk in row:
            if k in rk:
                val = row[rk].strip().strip("*")
                if val and val.lower() not in ("n/a", "-", "—"):
                    return val
    return default


# =====================================================================
# SECTION 3: GROUPING
# =====================================================================

def group_boq_items(items: list[dict]) -> dict:
    """
    Group parsed BOQ items by trade category.
    Returns: {category: [variant_dicts]}

    Filters out invalid categories like:
    - Numeric-only entries ("1.0", "2.0", "65+", etc.)
    - Generic project/section headers ("Project General Preliminaries", etc.)
    """
    import re

    # Helper to check if a category is invalid (not a real BOQ item)
    def is_valid_category(category: str) -> bool:
        if not category or not category.strip():
            return False

        cat = category.strip()

        # Skip if purely numeric (e.g., "1.0", "2.0", "65+", "20+", "5")
        if re.match(r'^[0-9.\-+]+$', cat):
            return False

        # Skip if it looks like a quantity suffix (e.g., "65+", "20+", "15+")
        if re.match(r'^[0-9]+[\+\-]?$', cat):
            return False

        # Skip common document/section headers that aren't BOQ items
        skip_headers = [
            "project general preliminaries",
            "general preliminaries",
            "preliminaries",
            "project overview",
            "scope of work",
            "bill of quantities",
            "boq",
            "table of contents",
            "index",
            "annexure",
            "annexures",
            "appendix",
            "appendices",
            "drawing list",
            "drawing index",
            "project section headers",
            "section headers",
            "project headers",
            "general items",
            "project overheads",
        ]
        if cat.lower() in skip_headers:
            return False

        # Skip categories that contain 'header' or 'section header' as a substring
        cat_lower = cat.lower()
        if any(kw in cat_lower for kw in ['section header', 'project header', 'general header']):
            return False

        # Skip if variant looks like just a number
        return True

    grouped = defaultdict(list)

    for item in items:
        category = item.get("trade_category") or normalize_product(
            item.get("product", "")
        )

        # Filter out invalid categories
        if not is_valid_category(category):
            continue

        raw_variant = item.get("product", "")
        clean_variant = _strip_category_from_variant(raw_variant, category)

        # Skip if variant is also numeric-only
        if not clean_variant or not clean_variant.strip():
            continue
        if re.match(r'^[0-9.\-+]+$', clean_variant.strip()):
            continue

        grouped[category].append({
            "variant":     clean_variant,
            "description": item.get("description", ""),
            "qty":         item.get("quantity", ""),
            "unit":        item.get("unit", ""),
            "rate":        item.get("rate", ""),
            "amount":      item.get("amount", ""),
            "boq_class":   item.get("boq_class", "A Class"),
        })

    grouped = {k: v for k, v in grouped.items() if v}
    return dict(sorted(grouped.items()))


def _strip_category_from_variant(raw_variant: str, category: str) -> str:
    """Remove the canonical category name from the raw variant string."""
    if not raw_variant:
        return raw_variant

    result = raw_variant

    paren_match = re.search(r'\(([^)]+)\)', category)
    if paren_match:
        abbreviation = paren_match.group(1)
        base_name = category[:paren_match.start()].strip()
        result = re.sub(rf'(?i)\b{re.escape(abbreviation)}\b', '', result)
        result = re.sub(rf'(?i){re.escape(base_name)}', '', result)
    else:
        result = re.sub(rf'(?i){re.escape(category)}', '', result)

    _EXTRA_STRIP = {
        "Outdoor Unit": [r"outdoor\s*unit", r"\bodu\b", r"outdoor",
                         r"condensing\s*unit", r"condenser\s*unit"],
        "VRF/VRV Indoor Unit": [r"indoor\s*unit", r"\bidu\b"],
        "Chiller": [r"chiller"],
        "Pump": [r"pump"],
        "Valve": [r"valve"],
    }
    for pattern in _EXTRA_STRIP.get(category, []):
        result = re.sub(rf'(?i)\s*{pattern}\s*', ' ', result)

    result = re.sub(r'\s+', ' ', result).strip().strip("-–—,.")
    return result if result else raw_variant


# =====================================================================
# SECTION 4: FORMATTERS
# =====================================================================

def format_grouped_boq_markdown(grouped: dict) -> str:
    """
    Format grouped BOQ dict into clean markdown for Streamlit display.
    """
    if not grouped:
        return "_No BOQ items found._"

    lines = ["## Bill of Quantities — Grouped Summary\n"]

    for category, variants in grouped.items():
        lines.append(f"### {category}")
        lines.append("")
        lines.append("| Variant | Description | Unit | Qty | Rate | Amount | Class |")
        lines.append("|---------|-------------|------|-----|------|--------|-------|")

        for v in variants:
            row = (
                f"| {v.get('variant','')} "
                f"| {v.get('description','')} "
                f"| {v.get('unit','')} "
                f"| {v.get('qty','')} "
                f"| {v.get('rate','')} "
                f"| {v.get('amount','')} "
                f"| {v.get('boq_class','')} |"
            )
            lines.append(row)

        lines.append("")

    return "\n".join(lines)


# =====================================================================
# SECTION 5: OPENAI BOQ CLEANING STEP  (hybrid accuracy layer)
# =====================================================================

_BOQ_CLEAN_SYSTEM_PROMPT = (
    "You are a Bill of Quantities (BOQ) formatting expert. "
    "Your job is to clean a raw BOQ markdown table without losing ANY real items."
)

_BOQ_CLEAN_USER_TEMPLATE = """Clean the BOQ markdown table below.

RULES — READ ALL BEFORE STARTING:
1. Keep ALL valid product/material rows. Do NOT remove real items.
2. Remove rows that are:
   - Section headers (e.g. rows where product is just "1.0", "2.0", a heading like "HVAC Works")
   - Duplicate header rows (S.No, Product, Description, etc.)
   - Completely empty rows
   - Separator rows (dashes only)
   - Summary/total rows ("Grand Total", "Sub Total", etc.)
3. Fix markdown table formatting:
   - Ensure consistent column count across all rows
   - Ensure pipe separators are correct
   - Ensure one header row + separator + data rows per table
4. Keep the original A Class / B Class separation if present.
5. Re-number S.No sequentially per class (1, 2, 3...).
6. Output format must be valid markdown tables ONLY. No explanation text.
7. Column order: S.No | Product/Material Name | Description | Unit | Quantity | Rate | Amount
8. If Rate or Amount are missing, leave those cells empty but keep the row.

RAW BOQ TABLE:
{raw_table}

CLEANED BOQ TABLE:
"""


def _openai_clean_boq_table(raw_text: str) -> str:
    """
    Use OpenAI gpt-4o-mini to clean and standardise the raw BOQ markdown.
    This is the hybrid accuracy layer between Gemini extraction and parsing.

    Returns cleaned markdown text, or original text if OpenAI fails.
    """
    try:
        import time
        from openai import OpenAI

        api_key = os.environ.get("OPENAI_API_KEY", "")
        if not api_key or api_key == "your-openai-api-key-here":
            print("[BOQProcessor] No OpenAI key — skipping cleaning step")
            return raw_text

        client = OpenAI(api_key=api_key)

        user_msg = _BOQ_CLEAN_USER_TEMPLATE.format(raw_table=raw_text)

        for attempt in range(3):
            try:
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    temperature=0.1,
                    max_tokens=4096,
                    messages=[
                        {"role": "system", "content": _BOQ_CLEAN_SYSTEM_PROMPT},
                        {"role": "user",   "content": user_msg},
                    ],
                )
                cleaned = response.choices[0].message.content.strip()

                # Basic sanity: cleaned output must contain pipe-separated rows
                pipe_lines = [l for l in cleaned.splitlines() if "|" in l]
                if len(pipe_lines) < 2:
                    print("[BOQProcessor] OpenAI cleaning returned too few table rows — using raw")
                    return raw_text

                print(f"[BOQProcessor] OpenAI cleaned BOQ: "
                      f"{len(raw_text)} → {len(cleaned)} chars, "
                      f"{len(pipe_lines)} table rows")
                return cleaned

            except Exception as e:
                err = str(e).lower()
                if "429" in err or "rate" in err:
                    wait = (2 ** attempt) * 2
                    print(f"[BOQProcessor] OpenAI rate limit — retry in {wait}s")
                    time.sleep(wait)
                    continue
                print(f"[BOQProcessor] OpenAI cleaning error: {e}")
                return raw_text

    except ImportError:
        print("[BOQProcessor] OpenAI package not installed — skipping cleaning")
    except Exception as e:
        print(f"[BOQProcessor] OpenAI cleaning failed: {e}")

    return raw_text


# =====================================================================
# SECTION 6: VALIDATION
# =====================================================================

# Words that indicate a row is actually a table header, not a product
_HEADER_WORDS = {
    "s.no", "sno", "sr.no", "sr no", "no.", "sl.no",
    "product", "product name", "product/material", "product/material name",
    "material", "materials/products",
    "description", "desc",
    "unit", "uom",
    "quantity", "qty",
    "rate", "amount", "total",
    "section", "section/trade",
}


def _validate_boq_items(items: list) -> list:
    """
    Post-parse validation to remove invalid rows that slipped through.

    Removes:
      - Rows with blank/empty product names
      - Rows where product is numeric-only (section numbers like "1.0", "2.0")
      - Rows where product is a header keyword ("S.No", "Product", etc.)
      - Exact duplicate rows (same product + description + quantity)
    """
    if not items:
        return items

    validated = []
    seen_fingerprints = set()

    for item in items:
        product = (item.get("product") or "").strip()

        # ── Skip blank products ──
        if not product:
            continue

        # ── Skip numeric-only entries (section headers) ──
        if re.match(r'^[\d.\-+/]+$', product):
            continue

        # ── Skip if product is a header keyword ──
        product_lower = product.lower().strip("./ *:")
        if product_lower in _HEADER_WORDS:
            continue

        # ── Skip total/subtotal rows ──
        if product_lower in ("total", "sub total", "subtotal", "grand total",
                             "**total**", "**sub total**", "**grand total**"):
            continue

        # ── Skip rows with very short, non-descriptive product names ──
        if len(product) < 2:
            continue

        # ── Deduplicate (same product + description + qty) ──
        desc = (item.get("description") or "").strip()
        qty  = (item.get("quantity") or "").strip()
        fingerprint = f"{product_lower}|{desc.lower()}|{qty}"
        if fingerprint in seen_fingerprints:
            continue
        seen_fingerprints.add(fingerprint)

        validated.append(item)

    removed = len(items) - len(validated)
    if removed > 0:
        print(f"[BOQProcessor] Validation removed {removed} invalid/duplicate rows "
              f"({len(items)} → {len(validated)})")

    return validated


# =====================================================================
# SECTION 7: MAIN ENTRY POINT  (hybrid pipeline)
# =====================================================================

def process_boq_text(raw_text: str, use_gemini: bool = True) -> dict:
    """
    Full hybrid pipeline:
        Gemini raw text
        → OpenAI gpt-4o-mini clean + standardise
        → parse_boq_table()
        → _validate_boq_items()
        → auto_classify_items()  (Gemini)
        → group_boq_items()
        → format

    Returns:
        {
            "items":    list,
            "grouped":  dict,
            "markdown": str,
            "email_text": str,
        }
    """
    # ── Step 1: OpenAI cleaning (hybrid accuracy layer) ──
    cleaned_text = _openai_clean_boq_table(raw_text)

    # ── Step 2: Parse markdown tables ──
    items = parse_boq_table(cleaned_text)

    # If cleaning produced fewer items, try parsing raw text too and merge
    if len(items) == 0:
        print("[BOQProcessor] Cleaned text yielded 0 items — retrying with raw text")
        items = parse_boq_table(raw_text)

    # ── Step 3: Validate — remove blanks, headers, duplicates ──
    items = _validate_boq_items(items)

    # ── Step 4: Classify with Gemini ──
    if use_gemini:
        items = auto_classify_items(items)

    grouped = group_boq_items(items)
    md = format_grouped_boq_markdown(grouped)

    return {
        "items":      items,
        "grouped":    grouped,
        "markdown":   md,
    }


# =====================================================================
# SECTION 8: QUICK TEST
# =====================================================================

if __name__ == "__main__":
    sample = """
## A Class (Engineering Long-Lead)

| S.No | Product/Material Name | Description | Unit | Quantity | Rate | Amount |
|------|----------------------|-------------|------|----------|------|--------|
| 1 | 20HP VRF Outdoor Unit | Heat pump VRF condensing unit | Nos | 2 | | |
| 2 | 14HP VRF Outdoor Unit | Heat pump VRF condensing unit | Nos | 1 | | |
| 3 | 4-way Cassette Indoor Unit 1.5TR | Ceiling cassette FCU | Nos | 24 | | |
| 4 | AHU 5000 CFM | Double-skin air handling unit | Nos | 4 | | |

## B Class (Non-Engineering Long-Lead)

| S.No | Product/Material Name | Description | Unit | Quantity | Rate | Amount |
|------|----------------------|-------------|------|----------|------|--------|
| 1 | Civil Foundation Work | RCC pad foundation for chillers | LS | 1 | | |
| 2 | Exhaust Fan 500CFM | Toilet exhaust axial fan | Nos | 30 | | |
| 3 | MS GI Duct 0.6mm | Rectangular GI ductwork | Sqm | 2000 | | |
| 4 | Control Cable 2C x 1.0 | FR XLPE flexible 2-core 1.0sqmm | Rmt | 600 | | |
"""

    result = process_boq_text(sample, use_gemini=False)

    print(f"\nParsed {len(result['items'])} items")
    print(f"Grouped into {len(result['grouped'])} categories:")
    for cat, variants in result["grouped"].items():
        print(f"  {cat}: {len(variants)} variant(s)")
        for v in variants:
            print(f"    - {v['variant']}  [{v['boq_class']}]  desc: {v['description'][:60]}")

    print("\n--- EMAIL PREVIEW (no specs) ---")
    print(result["email_text"][:1000])