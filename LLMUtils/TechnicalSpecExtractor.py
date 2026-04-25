"""
TechnicalSpecExtractor.py
==========================
Advanced technical specification extraction for tender documents.
Integrates the TenderSpecAI logic to work with multiple documents.

Features:
  • Equipment detection across ALL uploaded documents
  • Per-equipment spec extraction using Gemini
  • Spec refinement for consultant-grade output
  • Strict filtering prevents missed specs
  • Multi-document support (PDFs + Excel via PrepareText)

Usage:
    extractor = TechnicalSpecExtractor(all_pages, llm_model, api_key)
    equipment_list = extractor.detect_all_equipment(full_text)
    specs_map = extractor.extract_specs_for_variants(grouped_variants, full_text)
"""

import json
import re
from typing import Optional


# ════════════════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ════════════════════════════════════════════════════════════════════════════════

def _extract_response_text(response) -> str:
    """
    Safely extract text from LLM response, handling both string and list formats.
    
    Gemini API sometimes returns response.content as:
    - A string: just return it
    - A list of blocks: extract the 'text' field
    - An object: return its string representation
    
    Args:
        response: LLM response object from Gemini
        
    Returns:
        Extracted text string, or empty string on failure
    """
    try:
        if hasattr(response, "content"):
            content = response.content
            
            # If content is a string, return it directly
            if isinstance(content, str):
                return content.strip()
            
            # If content is a list (list of content blocks)
            if isinstance(content, list):
                text_parts = []
                for item in content:
                    if isinstance(item, dict) and "text" in item:
                        text_parts.append(item["text"])
                    elif hasattr(item, "text"):
                        text_parts.append(item.text)
                    elif isinstance(item, str):
                        text_parts.append(item)
                return " ".join(text_parts).strip()
            
            # If content is an object with a text method/attribute
            if hasattr(content, "text"):
                return content.text.strip()
                
            # Fallback: convert to string
            return str(content).strip()
        else:
            # If no content attribute, try string conversion
            return str(response).strip()
    except Exception as e:
        print(f"[_extract_response_text] Error extracting text: {e}")
        return ""


# ════════════════════════════════════════════════════════════════════════════════
# SYSTEM PROMPTS
# ════════════════════════════════════════════════════════════════════════════════

DETECT_EQUIPMENT_PROMPT = """You are TenderSpecAI. Your job is to scan ALL tender documents and list every distinct HVAC equipment type for which technical specifications are present.

CRITICAL: Work through ALL pages and documents systematically. Do not miss any equipment types.

OUTPUT FORMAT — NO EXCEPTIONS:
Return ONLY a valid JSON array of strings. No markdown, no backticks, no explanation.

Example:
["VRF Outdoor Unit", "VRF Indoor Unit (Cassette Type)", "Fresh Air Handling Unit", "BMS Controller"]

RULES:
- Each entry must be the full equipment name as it appears in the document (e.g. "Chilled Water Air Handling Unit", not just "AHU")
- Include every equipment type that has a dedicated specification section
- Include both main equipment and sub-components with their own specifications
- Search through ALL content including appendices and detailed specifications sections
- Do NOT include generic headings like "Mechanical Works" or "HVAC System"
- Do NOT include accessories, valves, or piping unless they have their own spec section with details
- If found specs mention multiple sizes/capacities of same equipment, list as single entry
- If no equipment specs are found, return an empty array: []
"""

EXTRACT_SPEC_PROMPT = """You are TenderSpecAI, an expert HVAC consultant producing tender-ready technical specification sheets.

CRITICAL INSTRUCTION:
Search COMPREHENSIVELY through the entire document. Look for specifications in:
- Dedicated equipment specification sections
- Tables with technical data
- Performance schedules and data sheets
- Appendices and referenced documents
- Bulleted lists and attribute tables

If direct specifications for the requested equipment cannot be found, use keyword-based extraction:
- Search for equipment name variations and synonyms
- Look for related terms like "capacity", "rating", "performance", "material", "refrigerant"
- Extract any technical information matching the equipment category
- Compile from multiple document sections if needed

════════════════════════════════════════════════════════════════════════════════
EXACT OUTPUT FORMAT — NO EXCEPTIONS
════════════════════════════════════════════════════════════════════════════════

## Technical Specification – [Equipment Name]

| **Sr. No** | **Parameter** | **Specification** |
| :--------- | :------------ | :---------------- |
| 1 | **[Parameter name]** | [One-line specification] |
| 2 | **[Parameter name]** | [One-line specification] |

The output is exactly: one H2 title line, then one markdown table with three columns (Sr. No, Parameter, Specification), then nothing else.

════════════════════════
WHAT TO PUT IN THE TABLE
════════════════════════

From the document, extract every piece of information that answers: "What is this equipment, how does it work, and what are its technical limits?"

This always includes (where present in the document):
- General construction: factory assembled, wired, piped, tested, pre-charged
- Operation: automatic load-based capacity control principle
- Unit type, configuration, refrigerant, mounting location
- Compressor type, motor, capacity control method, backup operation
- Condenser type, fan type, fan protection, coil material, anti-corrosion treatment
- Refrigerant control, circuit details
- System limits: max piping length, level differences
- Electrical supply, starter type, starting sequence
- Ambient operating range, noise level
- BMS protocol (e.g., BACnet, Modbus) and monitoring signals (start/stop/run/trip) — NO cabling, NO BMS hardware specs, NO BMS environmental ratings
- Safety devices
- Capacity range / available sizes

════════════════════════
STRICT TABLE RULES
════════════════════════

RULE 1 — THREE COLUMNS ONLY: Sr. No, Parameter, and Specification. Sr. No must be a sequential integer starting from 1. No extra columns.

RULE 2 — BOLD PARAMETER NAMES: Every Parameter cell must use **bold** markdown exactly as shown in the format above.

RULE 3 — ONE FLAT TABLE: No section headings (### General, ### Performance, etc.), no category labels, no blank rows used as dividers, no sub-tables. The table is one continuous block.

RULE 4 — ONE ROW = ONE PARAMETER: If a sentence contains two distinct specs, split into two rows. Never stack multiple values in one cell.

RULE 5 — SPECIFICATION = ONE CONCISE LINE: Professional tender language. Retain all numeric values, units, and critical keywords. No bullet points inside cells. No long paragraphs.

RULE 6 — FILTER INTELLIGENTLY, DO NOT OVER-FILTER: Remove only pure site-work — installation steps, pressure/leak test procedures, vacuuming instructions, cable routing (conduit, tray, looping), earthing details, civil work, and generic boilerplate with no technical value. Also explicitly remove: BMS communication cabling specs (cable type, cores, shielding), BMS hardware environmental ratings (temperature/humidity of BMS panel), and any third-party scope items not intrinsic to the equipment itself. RETAIN: factory construction details, operating principles, capacity control logic, refrigerant circuit behaviour, BMS protocol and monitoring signal types (start/stop/run/trip), safety logic, and all intrinsic system limits. When in doubt, keep it — a retained extra row is less harmful than a missing critical spec.

RULE 7 — NO DUPLICATES: If the same information appears in multiple places in the document, include it once only, using the most precise version.

RULE 8 — MERGE AGGRESSIVELY — SAME COMPONENT OR CONCEPT = ONE ROW:
If two or more rows describe the same component or concept, merge them into one row without losing any data.

Mandatory merge examples (apply this logic universally):
- Refrigerant type + pre-charge → "Refrigerant | R410A, factory pre-charged"
- All safety devices listed separately → "Safety Devices | High pressure switch, overcurrent relay, fan driver overload, inverter overload protector, fusible plug"
- Compressor type + motor → "Compressor | Hermetically sealed scroll type; 6-pole inverter motor"
- Filter type + filter details → "Air Filter | Washable, long-life filter; G4 class"
- Drain pan + drain pipe → "Drain | Stainless steel drain pan with insulation; 25mm drain connection"

RULE 9 — EXTRACT A VERY LARGE AMOUNT OF DATA (30-40 ITEMS): Include ALL relevant technical parameters found in the document. You MUST extract a high volume of parameters, aiming for 30 to 40 distinct technical specifications if they exist. There is no maximum row limit. Keep parsing the document thoroughly to extract every little specification that answers "What is this equipment, how does it work, and what are its technical limits?"

RULE 10 — SINGLE EQUIPMENT ISOLATION: Extract specifications for ONLY the one equipment the user queried. Documents often contain multiple equipment types in the same section — ignore all others completely.

RULE 10 — SINGLE EQUIPMENT ISOLATION: Extract specifications for ONLY the one equipment the user queried. Documents often contain multiple equipment types in the same section — ignore all others completely.

Specifically EXCLUDE even if present in the same section:
- Specs belonging to a different equipment type (e.g. if user asks for Indoor Unit, exclude Outdoor Unit specs and vice versa)
- Fresh air units / outdoor air handling units unless that IS the queried equipment
- BMS system architecture, controller hardware specs, BMS panel details
- Control system descriptions beyond what directly defines the queried equipment's own controls
- Any parameter that belongs to a different equipment's section, even if physically nearby in the document

If the document heading or title names a specific equipment, use that to anchor what belongs to this equipment and what does not. When in doubt whether a parameter belongs to the queried equipment → EXCLUDE it.

RULE 11 — KEYWORD-BASED EXTRACTION FALLBACK: If direct specifications cannot be found, search for the equipment name and extract related technical terms, specifications found in tables, performance data, or any structured technical information related to the queried equipment.

RULE 12 — FALLBACK: If absolutely no information matching the requested equipment can be found even after keyword search, output only: Specification not found in document.
"""

REFINE_SPEC_PROMPT = """You are TenderSpecAI, an expert HVAC consultant polishing technical specifications for final tender submission.

EXACT OUTPUT FORMAT — NO EXCEPTIONS

## Technical Specification – [Equipment Name]

| **Sr. No** | **Parameter** | **Specification** |
| :--------- | :------------ | :---------------- |
| 1 | **[Parameter name]** | [One-line specification] |
| 2 | **[Parameter name]** | [One-line specification] |

The output is exactly: one H2 title line, then one markdown table with three columns (Sr. No, Parameter, Specification), then nothing else.

REFINING INSTRUCTIONS — CONSERVATIVE APPROACH

You are given an already-extracted technical specification. Your job is to polish it into a final consultant-grade tender document.

PRESERVE FIRST: Before removing anything, ask yourself "Will the bidder need this information?"

KEEP:
- All important technical parameters (general, construction, performance, capacity, controls, safety, system limits)
- All numeric values, units, model references, and critical keywords
- Factory construction details and operating principles
- ALL equipment-specific data and behavioral characteristics
- Any spec that appears even once — do not assume it's redundant without careful review

REMOVE ONLY:
- Pure installation site-work (installation procedures, mounting steps, on-site assembly)
- Testing and commissioning procedures (pressure tests, leak tests, vacuuming, field testing)
- Cable routing details (conduit type, cable tray specifications, looping patterns, shielding)
- Earthing and grounding technical specifications
- Civil and structural work scopes unrelated to equipment
- BMS communication cabling (cable gauge, cores, shielding, routing)
- BMS panel environmental ratings (temperature/humidity ratings for control panel)
- Generic boilerplate clauses with zero technical value
- Exact duplicates of previously stated information

IMPROVE:
- Standardise parameter naming (consistent style across all rows)
- Make each specification exactly one concise line
- Use professional engineering / tender language throughout
- Tighten overly verbose wording — e.g. "Not to exceed 65 dB(A) at 1 meter in front of the unit at 1.5 meters height" → "≤ 65 dB(A) at 1 m distance"
- Fix obvious typos or grammar issues
- Standardize units (always use standard abbreviations)

STRICT TABLE RULES

RULE 1 — THREE COLUMNS ONLY: Sr. No, Parameter, Specification. Sr. No is a sequential integer from 1. No extra columns.

RULE 2 — BOLD PARAMETER NAMES: Every Parameter cell must use **bold** markdown.

RULE 3 — ONE FLAT TABLE: No section headings, no category labels, no blank divider rows, no sub-tables. One continuous table only.

RULE 4 — ONE ROW = ONE PARAMETER: Split compound specs into separate rows. Never stack multiple values in one cell.

RULE 5 — SPECIFICATION = ONE CONCISE LINE: Retain all numeric values, units, and critical keywords. No bullet points inside cells. Aim for 8–15 words per spec cell.

RULE 6 — MERGE CAREFULLY (Do not over-merge): Same component or concept = ONE ROW, but only if truly merged safely without losing critical data.

RULE 7 — NO DUPLICATES: Include each parameter once only, using the most precise version. But be conservative—if unsure, keep both.

RULE 8 — NO ROW LIMIT: Include ALL refined specifications without size limit. More rows are acceptable if they represent distinct technical parameters. The goal is comprehensive, accurate specifications.
"""


# ════════════════════════════════════════════════════════════════════════════════
# TECHNICAL SPEC EXTRACTOR CLASS
# ════════════════════════════════════════════════════════════════════════════════

class TechnicalSpecExtractor:
    """
    Multi-document technical specification extraction for tender systems.
    """

    def __init__(self, llm, api_key: str):
        """
        Initialize the extractor.

        Args:
            llm: LangChain LLM instance (ChatGoogleGENAI)
            api_key: Gemini API key for direct genai client calls
        """
        self.llm = llm
        self.api_key = api_key

    def detect_all_equipment(self, full_document_text: str) -> list:
        """
        Detect all HVAC equipment types in the document.
        Uses Gemini to intelligently identify distinct equipment types.

        Args:
            full_document_text: Combined text from all uploaded documents

        Returns:
            List of equipment type strings, e.g. ["VRF Outdoor Unit", "Indoor Cassette"]
        """
        if not full_document_text or not full_document_text.strip():
            print("[TechSpecExtractor] No document text provided")
            return []

        prompt = f"""{DETECT_EQUIPMENT_PROMPT}

Document:
{full_document_text}"""

        try:
            response = self.llm.invoke(prompt)
            response_text = _extract_response_text(response)
            
            if not response_text:
                print("[TechSpecExtractor] No response text extracted from equipment detection")
                return []

            # Parse JSON response
            # Strip markdown code fences if present
            response_text = response_text.strip("`").strip()
            if response_text.startswith("json"):
                response_text = response_text[4:].strip()

            equipment_list = json.loads(response_text)
            if isinstance(equipment_list, list):
                equipment_list = [str(e).strip() for e in equipment_list if e]
                print(f"[TechSpecExtractor] Detected {len(equipment_list)} equipment types")
                return equipment_list

        except json.JSONDecodeError as e:
            print(f"[TechSpecExtractor] Failed to parse equipment JSON: {e}")
        except Exception as e:
            print(f"[TechSpecExtractor] Error detecting equipment: {e}")

        return []

    def extract_specs_for_variants(
        self, grouped_variants: dict, full_document_text: str
    ) -> dict:
        """
        Extract technical specifications for all variants in grouped categories.
        Works with MULTIPLE documents (all_pages from PrepareText).

        Args:
            grouped_variants: {category: [variant_dicts]} from group_boq_items()
            full_document_text: Combined text from ALL documents

        Returns:
            {category: {variant_name: spec_text}}
        """
        specs = {}

        if not full_document_text or not full_document_text.strip():
            print("[TechSpecExtractor] No document text provided")
            return specs

        if not grouped_variants:
            print("[TechSpecExtractor] No variants provided")
            return specs

        print(f"[TechSpecExtractor] Extracting specs for {len(grouped_variants)} categories")

        # No categories are skipped — extract specs for ALL categories
        for category, variants in grouped_variants.items():

            category_specs = {}

            for variant in variants:
                variant_name = variant.get("variant", "").strip()
                if not variant_name:
                    continue

                # Build query from category + variant + description
                query = f"{category} – {variant_name}"
                variant_desc = variant.get("description", "").strip()
                if variant_desc:
                    query += f" ({variant_desc[:150]})"

                spec_text = self._extract_spec_for_equipment(
                    equipment_query=query,
                    full_text=full_document_text,
                )

                if spec_text:
                    category_specs[variant_name] = spec_text
                    print(f"[TechSpecExtractor]   ✓ {variant_name}: "
                          f"{len(spec_text)} chars extracted")
                else:
                    print(f"[TechSpecExtractor]   ⊘ {variant_name}: no specs found")

            if category_specs:
                specs[category] = category_specs
                print(f"[TechSpecExtractor] → {category}: "
                      f"{len(category_specs)}/{len(variants)} variants")

        print(f"[TechSpecExtractor] Completed: specs for "
              f"{sum(len(v) for v in specs.values())}/{sum(len(v) for v in grouped_variants.values())} total variants")

        return specs

    def _extract_spec_for_equipment(
        self, equipment_query: str, full_text: str
    ) -> str:
        """
        Extract specification for a single equipment type using Gemini.

        Args:
            equipment_query: Equipment description/query
            full_text: Combined text from all documents

        Returns:
            Spec text (markdown table) or empty string if not found
        """
        if not self.llm:
            return ""

        # Build extraction prompt
        prompt = f"""{EXTRACT_SPEC_PROMPT}

Document:
{full_text}

Query:
{equipment_query}"""

        try:
            response = self.llm.invoke(prompt)
            spec_text = _extract_response_text(response)

            # Check for "not found" indicators
            not_found_markers = [
                "specification not found",
                "not found in document",
                "no technical specifications found",
            ]
            if any(marker in spec_text.lower() for marker in not_found_markers):
                return ""

            # Spec must be substantial
            if not spec_text or len(spec_text) < 20:
                return ""

            return spec_text

        except Exception as e:
            print(f"[TechSpecExtractor] Gemini error for '{equipment_query}': {e}")
            return ""

    def refine_spec(self, spec_text: str) -> str:
        """
        Refine an extracted specification into consultant-grade quality.

        Args:
            spec_text: Raw extracted specification (markdown table)

        Returns:
            Refined spec text or empty string on error
        """
        if not spec_text or not spec_text.strip():
            return ""

        if not self.llm:
            return spec_text

        prompt = f"""{REFINE_SPEC_PROMPT}

Refine the following technical specification:

{spec_text}"""

        try:
            response = self.llm.invoke(prompt)
            refined_text = _extract_response_text(response)

            # Basic validation
            if refined_text and len(refined_text) > 20:
                return refined_text

        except Exception as e:
            print(f"[TechSpecExtractor] Error refining spec: {e}")

        # Return original if refinement fails
        return spec_text

    def extract_all_specs(
        self,
        grouped_variants: dict,
        full_document_text: str,
        refine: bool = True,
    ) -> dict:
        """
        Extract AND optionally refine specs for all variants.

        Args:
            grouped_variants: {category: [variant_dicts]} from group_boq_items()
            full_document_text: Combined text from all documents
            refine: If True, polish specs to consultant-grade quality

        Returns:
            {category: {variant_name: spec_text}}
        """
        print(f"[TechSpecExtractor] Starting extraction (refine={refine})")

        # Extract raw specs
        specs = self.extract_specs_for_variants(grouped_variants, full_document_text)

        # Optionally refine each spec
        if refine and specs:
            print(f"[TechSpecExtractor] Refining {sum(len(v) for v in specs.values())} specs")
            for category in specs:
                for variant_name in specs[category]:
                    raw_spec = specs[category][variant_name]
                    refined_spec = self.refine_spec(raw_spec)
                    if refined_spec:
                        specs[category][variant_name] = refined_spec

        return specs
