"""
EmailDescriptionBuilder.py
==========================
Handles vendor email generation with two modes:

FAST MODE (generate_email_fast)  — NEW / PREFERRED
  • Uses OpenAI gpt-4o-mini for dynamic content (intro, descriptions, closing)
  • Fixed HTML template built in Python — LLM never touches HTML
  • Product table built in code
  • Result cached per category+variants to avoid redundant calls
  • ~1–2 s per email vs 5–10 s previously

LEGACY MODE (build_html_email / generate_vendor_email_v2)
  • Kept for backward compatibility
  • No LLM call; uses BOQ row data only

Other utilities:
  • build_boq_description(variant) — description from BOQ row data
  • fetch_variant_tech_specs(...)  — strict per-variant RAG extraction
  • generate_specs_pdf(...)        — tech-spec PDF attachment
"""

import re
import os
import io
import json
import hashlib
import base64
from typing import Optional
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle
from reportlab.lib import colors


# =====================================================================
# EMAIL CACHE  (module-level, keyed by category + variants hash)
# =====================================================================
_email_cache = {}


def _cache_key(category: str, variants: list) -> str:
    """Deterministic hash of category + variants list."""
    blob = json.dumps(
        {"c": category, "v": [v.get("variant", "") for v in variants]},
        sort_keys=True,
    )
    return hashlib.md5(blob.encode()).hexdigest()


# =====================================================================
# EMAIL DYNAMIC CONTENT GENERATOR (Static template)
# =====================================================================

def _generate_dynamic_content(category: str, variants: list) -> dict:
    """
    Returns standard static intro and closing for the email instantly.
    The user can edit this further in the EmailDialog UI.
    """
    return {
        "intro": (
            f"Dear Sir/Madam,\n\n"
            f"We would like to request a quotation for the following {category} items.\n\n"
            f"Please review the specifications carefully and provide your best pricing."
        ),
        "closing": (
            "We look forward to receiving your competitive quotation at the earliest. "
            "Please do not hesitate to contact us for any clarifications."
        ),
    }


# =====================================================================
# FAST HTML EMAIL BUILDER  (template-driven, table in code)
# =====================================================================

def _build_product_table_html(variants: list) -> str:
    """
    Build the product HTML table entirely in Python — no LLM involvement.
    Uses the raw BOQ description from variant data directly.
    """
    rows = ""
    for i, variant in enumerate(variants):
        v_name  = variant.get("variant", "")
        qty     = variant.get("qty", "")
        unit    = variant.get("unit", "")
        v_class = variant.get("boq_class", "")
        desc    = variant.get("description", "") or v_name

        rows += f"""
                <tr>
                    <td style="text-align: center; font-weight: 600;">{i+1}</td>
                    <td><strong>{v_name}</strong></td>
                    <td style="color: #475569;">{desc}</td>
                    <td style="text-align: center;">{qty}</td>
                    <td style="text-align: center;">{unit}</td>
                    <td style="text-align: center; font-weight: 600;">{v_class}</td>
                </tr>
        """
    return rows


def generate_email_fast(
    category: str,
    variants: list,
    specs_map: Optional[dict] = None,
) -> dict:
    """
    Fast, template-driven email generation.

    Flow:
      1. Check cache → instant return if hit
      2. Call gpt-4o-mini for intro + descriptions + closing (~800 tokens)
      3. Build HTML table in Python code
      4. Inject dynamic content into fixed HTML template
      5. Cache result
      6. Generate specs PDF if specs_map provided

    Returns:
        {
            "success": True,
            "subject": "...",
            "body": "<html>...</html>",
            "body_without_specs": "<html>...</html>",
            "variants": [...],
            "techSpecPdf": {...} or {},
        }
    """
    key = _cache_key(category, variants)

    # ── Cache hit ────────────────────────────────────────
    if key in _email_cache:
        cached = _email_cache[key]
        print(f"[EmailGen] Cache HIT for '{category}' ({len(variants)} variants)")
        # Still regenerate PDF if specs changed
        pdf = generate_specs_pdf(specs_map, category) if specs_map else {}
        return {**cached, "techSpecPdf": pdf}

    # ── Generate dynamic content via OpenAI ──────────────
    print(f"[EmailGen] Generating email for '{category}' ({len(variants)} variants)")
    content = _generate_dynamic_content(category, variants)

    intro_text = content.get("intro", "")
    closing_text = content.get("closing", "")

    # ── Build table in code ──────────────────────────────
    table_rows_html = _build_product_table_html(variants)

    # ── Assemble final HTML from fixed template ──────────
    intro_html   = intro_text.replace("\n", "<br>")
    closing_html = closing_text.replace("\n", "<br>")

    body_html = f"""
    <html>
    <head>
    <style>
        body {{ font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; color: #333; line-height: 1.5; }}
        table {{ border-collapse: collapse; margin-top: 15px; font-size: 13px; width: 100%; max-width: 900px; }}
        th {{ background-color: #2a3c54; color: #ffffff; padding: 12px 10px; text-align: left; font-weight: 600; border: 1px solid #1e2b3c; }}
        td {{ padding: 10px; border: 1px solid #e2e8f0; vertical-align: top; }}
        tr:nth-child(even) {{ background-color: #f8fafc; }}
        .header {{ font-size: 18px; font-weight: 700; color: #2a3c54; margin-bottom: 20px; }}
        .note {{ margin-top: 20px; padding: 12px; background-color: #f0f4f8; border-left: 4px solid #2d6a9f; font-size: 13px; color: #333; }}
    </style>
    </head>
    <body>
        <div class="header">Request for Quotation of {category}</div>
        <div style="font-size: 14px;">{intro_html}</div>

        <table>
            <thead>
                <tr>
                    <th style="width: 40px; text-align: center;">S.No</th>
                    <th style="width: 180px;">Product/Material</th>
                    <th>BOQ Description</th>
                    <th style="width: 60px; text-align: center;">Qty</th>
                    <th style="width: 60px; text-align: center;">Unit</th>
                    <th style="width: 60px; text-align: center;">Class</th>
                </tr>
            </thead>
            <tbody>
    {table_rows_html}
            </tbody>
        </table>

        <div class="note">
            <strong>Technical Specifications Attached:</strong> Please see the attached PDF document for detailed technical specifications of all equipment items listed above.
        </div>

        <div style="margin-top: 20px; font-size: 14px;">{closing_html}</div>

        <div style="margin-top: 30px; font-size: 13px; color: #64748b;">
            <p>Please provide the following in your quotation:<br>
            - Unit price for each item<br>
            - Applicable taxes<br>
            - Delivery / lead time from order confirmation<br>
            - Compliance statement with technical specifications<br>
            - Warranty terms and after-sales support details</p>
            <p style="margin-top: 15px;">Best Regards,<br><strong>Tender Procurement Team</strong></p>
        </div>
    </body>
    </html>
    """

    # ── Cache the result ─────────────────────────────────
    result = {
        "success": True,
        "subject": f"Quotation Request – {category}",
        "body": body_html,
        "body_without_specs": body_html,
        "variants": variants,
    }
    _email_cache[key] = result
    print(f"[EmailGen] Cached email for '{category}'")

    # ── Specs PDF ────────────────────────────────────────
    pdf = generate_specs_pdf(specs_map, category) if specs_map else {}
    return {**result, "techSpecPdf": pdf}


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



# =====================================================================
# TECHNICAL SPECIFICATIONS PDF GENERATION
# =====================================================================

def parse_markdown_table(table_str: str) -> list:
    """
    Parse a markdown table into a list of lists (rows).
    Cleans bold markers and handles various markdown table formats.
    
    Expects format:
    | Col1 | Col2 | Col3 |
    | ---- | ---- | ---- |
    | Val1 | Val2 | Val3 |
    """
    try:
        lines = [line.strip() for line in table_str.split('\n') if line.strip().startswith('|')]
        if len(lines) < 2:
            return []
        
        rows = []
        for line in lines:
            # Remove leading/trailing |, split by |, clean each cell
            cells = [cell.strip() for cell in line.strip('|').split('|')]
            # Skip markdown separator rows (e.g. |---|---|---|)
            if all(re.match(r'^[\s:\-]+$', cell) for cell in cells if cell.strip()):
                continue
            # Clean bold markers from cells
            cells = [re.sub(r'\*\*(.*?)\*\*', r'\1', c).strip() for c in cells]
            if any(c for c in cells):  # At least one non-empty cell
                rows.append(cells)
        
        return rows
    except Exception as e:
        print(f"[parse_markdown_table] Error: {e}")
        return []


def generate_specs_pdf(specs_map: dict, category: str = "Technical Specifications") -> dict:
    """
    Generate a professional PDF containing technical specifications in tabular format.
    Uses reportlab Paragraph objects inside table cells for proper text wrapping.
    
    Args:
        specs_map: {variant_name: spec_table_markdown}
        category: Category name for the PDF title
        
    Returns:
        {
            "base64": base64-encoded PDF,
            "filename": "TechnicalSpecifications.pdf",
            "mimetype": "application/pdf"
        }
    """
    if not specs_map or not isinstance(specs_map, dict):
        return {}
    
    try:
        # Create PDF in memory
        pdf_buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            pdf_buffer, pagesize=A4,
            topMargin=0.5*inch, bottomMargin=0.5*inch,
            leftMargin=0.5*inch, rightMargin=0.5*inch,
        )
        
        # Styles
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=16,
            textColor=colors.HexColor('#1e3a5f'),
            spaceAfter=12,
            fontName='Helvetica-Bold'
        )
        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=12,
            textColor=colors.HexColor('#2d6a9f'),
            spaceAfter=8,
            spaceBefore=6,
            fontName='Helvetica-Bold'
        )
        # Cell styles for proper text wrapping inside table cells
        header_cell_style = ParagraphStyle(
            'HeaderCell',
            parent=styles['Normal'],
            fontSize=9,
            fontName='Helvetica-Bold',
            textColor=colors.whitesmoke,
            leading=12,
        )
        param_cell_style = ParagraphStyle(
            'ParamCell',
            parent=styles['Normal'],
            fontSize=8.5,
            fontName='Helvetica-Bold',
            textColor=colors.HexColor('#1e3a5f'),
            leading=11,
        )
        spec_cell_style = ParagraphStyle(
            'SpecCell',
            parent=styles['Normal'],
            fontSize=8.5,
            fontName='Helvetica',
            textColor=colors.HexColor('#334155'),
            leading=11,
        )
        sno_cell_style = ParagraphStyle(
            'SnoCell',
            parent=styles['Normal'],
            fontSize=8.5,
            fontName='Helvetica',
            textColor=colors.HexColor('#475569'),
            alignment=1,  # CENTER
            leading=11,
        )
        
        # Available width for the table (A4 width minus margins)
        page_width = A4[0] - 1.0 * inch  # left + right margin
        col_widths = [0.5*inch, 2.2*inch, page_width - 2.7*inch]
        
        # Build story
        story = []
        story.append(Paragraph(f"Technical Specifications – {category}", title_style))
        story.append(Spacer(1, 0.2*inch))
        
        has_content = False
        
        # Add each variant's specs
        for variant_name, spec_text in specs_map.items():
            if not spec_text or not str(spec_text).strip():
                continue
            
            spec_str = str(spec_text).strip()
            
            # Extract title if present (## Technical Specification – XYZ)
            title_match = re.search(r'##\s+Technical\s+Specification\s+[–-]\s*(.+?)(?:\n|$)', spec_str, re.IGNORECASE)
            if title_match:
                spec_title = title_match.group(1).strip()
                spec_str = re.sub(r'##\s+Technical\s+Specification\s+[–-]\s*.+?\n', '', spec_str, flags=re.IGNORECASE)
            else:
                spec_title = variant_name
            
            story.append(Paragraph(spec_title, heading_style))
            
            # Parse table from markdown
            table_rows = parse_markdown_table(spec_str)
            
            if table_rows and len(table_rows) >= 2:
                has_content = True
                
                # Build header row using Paragraph objects
                header_cells = table_rows[0]
                header_row = [
                    Paragraph(header_cells[i] if i < len(header_cells) else "", header_cell_style)
                    for i in range(3)
                ]
                
                # Build data rows using Paragraph objects for proper text wrapping
                data_rows = []
                for row in table_rows[1:]:
                    sno = row[0] if len(row) > 0 else ""
                    param = row[1] if len(row) > 1 else ""
                    spec = row[2] if len(row) > 2 else ""
                    
                    data_rows.append([
                        Paragraph(str(sno), sno_cell_style),
                        Paragraph(str(param), param_cell_style),
                        Paragraph(str(spec), spec_cell_style),
                    ])
                
                all_rows = [header_row] + data_rows
                
                table = Table(all_rows, colWidths=col_widths, repeatRows=1)
                table.setStyle(TableStyle([
                    # Header styling
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2a3c54')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    # Alignment
                    ('ALIGN', (0, 0), (0, -1), 'CENTER'),
                    ('ALIGN', (1, 0), (-1, -1), 'LEFT'),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    # Borders
                    ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
                    ('LINEBELOW', (0, 0), (-1, 0), 1.5, colors.HexColor('#1e2b3c')),
                    # Alternating row backgrounds
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
                    # Padding
                    ('TOPPADDING', (0, 0), (-1, -1), 6),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                    ('LEFTPADDING', (0, 0), (-1, -1), 6),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ]))
                story.append(table)
            else:
                # Fallback: display spec text as formatted paragraphs
                has_content = True
                fallback_style = ParagraphStyle(
                    'FallbackText',
                    parent=styles['Normal'],
                    fontSize=9,
                    textColor=colors.HexColor('#334155'),
                    leading=13,
                    spaceAfter=6,
                )
                # Split into lines and render each
                for line in spec_str.split('\n'):
                    cleaned = line.strip()
                    if cleaned:
                        # Convert markdown bold to reportlab bold
                        cleaned = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', cleaned)
                        # Remove markdown table artifacts
                        cleaned = re.sub(r'^\||\|$', '', cleaned).strip()
                        if cleaned:
                            story.append(Paragraph(cleaned, fallback_style))
            
            story.append(Spacer(1, 0.2*inch))
        
        if not has_content:
            story.append(Paragraph("No technical specifications available.", styles['Normal']))
        
        # Build PDF
        doc.build(story)
        pdf_bytes = pdf_buffer.getvalue()
        pdf_base64 = base64.b64encode(pdf_bytes).decode('utf-8')
        
        return {
            "base64": pdf_base64,
            "filename": f"TechnicalSpecifications_{category.replace(' ', '_')}.pdf",
            "mimetype": "application/pdf"
        }
    except Exception as e:
        print(f"[generate_specs_pdf] Error generating PDF: {e}")
        import traceback
        traceback.print_exc()
        return {}


# =====================================================================
# SECTION 1: BOQ DESCRIPTION BUILDER (no LLM, uses BOQ row data)
# =====================================================================

def build_boq_description(variant: dict) -> str:
    """
    Build a clean, human-readable description for a single BOQ variant
    using ONLY the data already present in the parsed BOQ row.

    Args:
        variant: A variant dict from group_boq_items() containing keys:
                 variant, description, qty, unit, rate, amount, boq_class

    Returns:
        A formatted description string specific to this variant.
        Never returns a description from another variant.
    """
    parts = []

    raw_desc = (variant.get("description") or "").strip()
    variant_name = (variant.get("variant") or "").strip()
    qty = (variant.get("qty") or "").strip()
    unit = (variant.get("unit") or "").strip()
    boq_class = (variant.get("boq_class") or "").strip()

    # Clean description — remove SITC prefix if present
    if raw_desc:
        cleaned = re.sub(
            r'(?i)^\s*(supply[,\s]*installation[,\s]*testing[,\s]*and[,\s]*commissioning'
            r'|supply[,\s]*install[,\s]*test[,\s]*and[,\s]*commission'
            r'|sitc\s*of|sitc)\s*[,\s]*',
            '',
            raw_desc
        ).strip().strip(",").strip()
        if cleaned:
            parts.append(cleaned)

    # If description is empty or too short, build from variant name
    if not parts or len(parts[0]) < 10:
        if variant_name:
            parts = [variant_name]

    # Append quantity context
    if qty and unit:
        parts.append(f"Quantity required: {qty} {unit}")
    elif qty:
        parts.append(f"Quantity required: {qty}")

    # Append class
    if boq_class:
        parts.append(f"Classification: {boq_class}")

    return "\n".join(parts) if parts else variant_name or "No description available."


# =====================================================================
# SECTION 2: PER-VARIANT TECH SPEC FETCHER (strict RAG isolation)
# =====================================================================

def fetch_variant_tech_specs(
    category: str,
    variant_name: str,
    variant_description: str,
    retriever,
    llm,
) -> str:
    """
    Fetch technical specifications for a SINGLE variant using strict
    RAG retrieval. Only document chunks that explicitly mention the
    variant name or its key terms are used — preventing cross-contamination.

    Args:
        category:             Trade category (e.g. "Outdoor Unit")
        variant_name:         Specific variant (e.g. "20HP VRF")
        variant_description:  BOQ description text for this variant
        retriever:            FAISS retriever from vector store
        llm:                  Gemini LLM instance

    Returns:
        Spec text string unique to this variant, or empty string if not found.
    """
    if not retriever or not llm:
        return ""

    # Build highly specific queries that include the variant name
    # to minimise retrieval of unrelated chunks
    search_terms = _extract_key_terms(variant_name, variant_description)

    queries = []
    for term in search_terms[:3]:
        queries.append(f"{term} technical specification")
        queries.append(f"{term} capacity rating performance")
        queries.append(f"{category} {term} material standard")

    # Retrieve and deduplicate chunks
    seen = set()
    candidate_docs = []
    for q in queries:
        try:
            # Use .invoke() method (LangChain 0.1+) instead of .get_relevant_documents()
            docs = retriever.invoke(q)
            for doc in docs:
                fingerprint = hash(doc.page_content[:200])
                if fingerprint not in seen:
                    seen.add(fingerprint)
                    candidate_docs.append(doc)
        except Exception as e:
            print(f"[EmailDescriptionBuilder] Retrieval error for '{q}': {e}")

    if not candidate_docs:
        print(f"[EmailDescriptionBuilder] No docs found for variant: {variant_name}")
        return ""

    # STRICT FILTER: Only keep chunks that explicitly mention the variant
    # or its key terms — this prevents the same chunk being used for
    # multiple variants and causing duplicate descriptions
    relevant_docs = _filter_docs_by_variant(candidate_docs, search_terms)

    if not relevant_docs:
        # Fallback: use top 5 candidate docs if strict filter yields nothing
        relevant_docs = candidate_docs[:5]
        print(f"[EmailDescriptionBuilder] Strict filter empty for {variant_name}, using top 5 candidates")

    context = "\n\n---\n\n".join(doc.page_content for doc in relevant_docs)

    # Build strict isolation prompt
    prompt = _build_spec_extraction_prompt(category, variant_name, variant_description, context)

    try:
        response = llm.invoke(prompt)
        spec_text = _extract_response_text(response)

        not_found = f"No technical specifications found for {category}"
        if not_found.lower() in spec_text.lower() or not spec_text:
            return ""

        return spec_text

    except Exception as e:
        print(f"[EmailDescriptionBuilder] LLM error for {variant_name}: {e}")
        return ""


def _extract_key_terms(variant_name: str, description: str) -> list:
    """
    Extract the most distinctive search terms from a variant name
    and its description. Prioritises numbers, model specs, and
    technical identifiers over generic words.
    """
    terms = []

    # The full variant name is the most specific term
    if variant_name and len(variant_name) > 3:
        terms.append(variant_name)

    # Extract numeric specs (e.g. "20HP", "4.15TR", "2000CFM", "100mm")
    numeric_specs = re.findall(
        r'\d+(?:\.\d+)?\s*(?:HP|TR|kW|CFM|Rmt|mm|dia|bar|L/s|m³/h|sqm|kg|nos|ton)',
        f"{variant_name} {description}",
        re.IGNORECASE
    )
    terms.extend(numeric_specs[:3])

    # Extract model-like identifiers (e.g. "4-way", "VRF", "CPVC")
    model_terms = re.findall(r'\b[A-Z0-9][A-Z0-9/-]{2,}\b', variant_name)
    terms.extend(model_terms[:2])

    # Deduplicate while preserving order
    seen = set()
    unique_terms = []
    for t in terms:
        t_clean = t.strip()
        if t_clean and t_clean.lower() not in seen:
            seen.add(t_clean.lower())
            unique_terms.append(t_clean)

    return unique_terms if unique_terms else [variant_name]


def _filter_docs_by_variant(docs: list, search_terms: list) -> list:
    """
    Keep only document chunks that explicitly contain at least one
    of the search terms. This is the core deduplication guard —
    it prevents the same chunk from being used for multiple variants.
    """
    if not search_terms:
        return docs

    filtered = []
    for doc in docs:
        content_lower = doc.page_content.lower()
        for term in search_terms:
            term_lower = term.lower()
            # Check for term presence (partial match for numeric specs)
            if len(term_lower) >= 4 and term_lower in content_lower:
                filtered.append(doc)
                break
            # For very short terms, require word boundary
            elif len(term_lower) < 4:
                if re.search(rf'\b{re.escape(term_lower)}\b', content_lower):
                    filtered.append(doc)
                    break

    return filtered


def _build_spec_extraction_prompt(
    category: str,
    variant_name: str,
    variant_description: str,
    context: str,
) -> str:
    """
    Build a strict isolation prompt for extracting specs of ONE variant.
    Explicitly forbids including information about other products.
    """
    return f"""You are a Technical Specification Extraction Engine.

STRICT ISOLATION RULE (CRITICAL):
Extract ONLY information that explicitly mentions "{variant_name}" or directly
describes it based on: "{variant_description[:200]}".
If a paragraph does NOT mention this exact product or its key identifiers,
SKIP IT ENTIRELY. Do NOT include information about other products or equipment.

PRODUCT: {variant_name}
CATEGORY: {category}
BOQ DESCRIPTION: {variant_description[:300]}

TASK:
From the document content below, extract ALL technical specifications
that specifically apply to "{variant_name}".

OUTPUT FORMAT:
TECHNICAL SPECIFICATIONS:
- Capacity / Rating: [extract exact values]
- Performance: [COP, EER, efficiency values if present]
- Electrical: [voltage, phase, power consumption]
- Refrigerant: [type and charge if applicable]
- Materials: [casing, coil, components]
- Standards: [IS, ASHRAE, BEE standards referenced]
- Dimensions / Weight: [if available]
- Operating Conditions: [ambient range, temperatures]
- Special Features: [controls, protection, accessories]
- Installation Notes: [mounting, clearances, connections]

If NO information specific to "{variant_name}" is found, output exactly:
"No technical specifications found for {category} - {variant_name}."

DOCUMENT CONTENT:
{context}
"""


# =====================================================================
# SECTION 3: LEGACY EMAIL BODY BUILDER (kept for backward compatibility)
# =====================================================================

def build_email_body(
    category: str,
    variants: list,
    specs_map: Optional[dict] = None,
    include_tech_specs: bool = False,
) -> str:
    """
    Returns only the editable introductory text for the vendor email.
    The actual HTML table is appended dynamically when sending.
    """
    return (
        "Dear Sir/Madam,\n\n"
        f"We would like to request a quotation for the following {category} items:\n\n"
        "Please review the specifications carefully and provide your best pricing."
    )

def md_table_to_html(md_str: str) -> str:
    lines = [L.strip() for L in md_str.strip().split('\n') if L.strip()]
    if not lines: return ""
    
    html = "<table style='border-collapse: collapse; width: 100%; margin-top: 10px; font-size: 13px;'>"
    in_table = False
    for line in lines:
        if line.startswith('|') and line.endswith('|'):
            if not in_table:
                html += "<tbody>"
                in_table = True
            if re.match(r'^\|[-\s:|]+\|$', line):
                continue
            cells = [c.strip() for c in line.split('|')[1:-1]]
            html += "<tr>"
            for c in cells:
                c = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', c)
                html += f"<td style='padding: 8px; border: 1px solid #ddd;'>{c}</td>"
            html += "</tr>"
        else:
            if in_table:
                html += "</tbody></table>"
                in_table = False
            if line.startswith('## '):
                html += f"<h4>{line[3:]}</h4>"
            elif line.startswith('### '):
                html += f"<h5>{line[4:]}</h5>"
            else:
                html += f"<p>{line}</p>"
                
    if in_table:
        html += "</tbody></table>"
        
    return html

def build_html_email(intro_text: str, variants: list, specs_map: dict = None) -> str:
    """
    Build HTML email with product table ONLY. 
    Technical specifications are now generated as a separate PDF attachment, 
    not embedded in the email body.
    
    Args:
        intro_text: Introduction text for the email
        variants: List of product variants
        specs_map: (Ignored - kept for backward compatibility) Specs go in PDF now
        
    Returns:
        HTML email string
    """
    intro_html = intro_text.replace('\n', '<br>')
    
    html = f"""
    <html>
    <head>
    <style>
        body {{ font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; color: #333; line-height: 1.5; }}
        table {{ border-collapse: collapse; margin-top: 15px; font-size: 13px; width: 100%; max-width: 900px; }}
        th {{ background-color: #2a3c54; color: #ffffff; padding: 12px 10px; text-align: left; font-weight: 600; border: 1px solid #1e2b3c; }}
        td {{ padding: 10px; border: 1px solid #e2e8f0; vertical-align: top; }}
        tr:nth-child(even) {{ background-color: #f8fafc; }}
        .header {{ font-size: 18px; font-weight: 700; color: #2a3c54; margin-bottom: 20px; }}
        .note {{ margin-top: 20px; padding: 12px; background-color: #f0f4f8; border-left: 4px solid #2d6a9f; font-size: 13px; color: #333; }}
    </style>
    </head>
    <body>
        <div class="header">Request for Quotation — Tender Project</div>
        <div style="font-size: 14px;">{intro_html}</div>
        
        <table>
            <thead>
                <tr>
                    <th style="width: 40px; text-align: center;">S.No</th>
                    <th style="width: 180px;">Product/Material</th>
                    <th>Description</th>
                    <th style="width: 60px; text-align: center;">Unit</th>
                    <th style="width: 60px; text-align: center;">Class</th>
                </tr>
            </thead>
            <tbody>
    """
    
    for i, variant in enumerate(variants, 1):
        v_name = variant.get('variant', '')
        desc = build_boq_description(variant).replace('\n', '<br>')
        unit = variant.get('unit', '')
        v_class = variant.get('boq_class', '')
        
        html += f"""
                <tr>
                    <td style="text-align: center; font-weight: 600;">{i}</td>
                    <td><strong>{v_name}</strong></td>
                    <td style="color: #475569;">{desc}</td>
                    <td style="text-align: center;">{unit}</td>
                    <td style="text-align: center; font-weight: 600;">{v_class}</td>
                </tr>
        """
        
    html += """
            </tbody>
        </table>
    """

    # NOTE: Technical Specifications are now ONLY in the PDF attachment, not in email body
    # This ensures cleaner emails and better spec formatting in dedicated PDF

    html += """
        <div class="note">
            <strong>📎 Technical Specifications Attached:</strong> Please see the attached PDF document for detailed technical specifications of all equipment items listed above.
        </div>
        
        <div style="margin-top: 30px; font-size: 13px; color: #64748b;">
            <p>Please provide the following in your quotation:<br>
            • Unit price for each item<br>
            • Applicable taxes<br>
            • Delivery / lead time from order confirmation<br>
            • Compliance statement with technical specifications<br>
            • Warranty terms and after-sales support details</p>
            <p style="margin-top: 15px;">Best Regards,<br><strong>Tender Procurement Team</strong></p>
        </div>
    </body>
    </html>
    """
    return html

def generate_vendor_email_v2(
    category: str,
    variants: list,
    specs_map: Optional[dict] = None,
    include_tech_specs: bool = False,
) -> dict:
    subject = f"Quotation Request – {category}"

    body_with_specs = build_email_body(
        category=category,
        variants=variants,
        specs_map=specs_map,
        include_tech_specs=True,
    )

    body_without_specs = build_email_body(
        category=category,
        variants=variants,
        specs_map={},
        include_tech_specs=False,
    )

    return {
        "subject": subject,
        "body": body_with_specs if include_tech_specs else body_without_specs,
        "body_without_specs": body_without_specs,
        "variants": variants,
    }
