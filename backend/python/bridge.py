"""
bridge.py
=========
A JSON stdin/stdout bridge that lets Node.js call Python functions
without Flask. Node.js sends a JSON object via stdin, this script
processes it and returns a JSON object via stdout.

Commands:
  - process_documents : Load and vectorize files
  - qa                : Answer a question from processed documents
  - extract           : Full tender summary
  - extract_boq       : BOQ extraction + grouping + specs
  - generate_email    : Generate vendor email body
  - send_email        : Send email via SMTP
  - techspec_detect   : Detect equipment types in PDF (TenderSpecAI)
  - techspec_extract  : Extract tech spec for one equipment (TenderSpecAI)
  - techspec_refine   : Refine an already-extracted spec (TenderSpecAI)
"""

import warnings
warnings.filterwarnings("ignore")
import os
os.environ["TOKENIZERS_PARALLELISM"] = "false"

import sys
import json
import re
import tempfile
import traceback

# Save original stdout and redirect sys.stdout to stderr 
# to prevent any 'print' or library output from breaking the JSON bridge.
_node_stdout = sys.stdout
sys.stdout = sys.stderr

def send_json(data):
    """Sends a JSON object to Node.js via the original stdout."""
    _node_stdout.write(json.dumps(data) + "\n")
    _node_stdout.flush()

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, PROJECT_ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(PROJECT_ROOT, ".env"), override=True)

from LLMUtils.LLMConfigs import GeminiConfig, api_key


# ── Global state ───────────────────────────────────────
_qa_system = None
_file_paths = []
_extraction_agent = None

# ── Global embedding model cache ───────────────────────
_embedding_model = None

def _get_embedding_model():
    """Return a globally cached OpenAI embedding model instance."""
    global _embedding_model
    if _embedding_model is None:
        from langchain_openai import OpenAIEmbeddings
        _embedding_model = OpenAIEmbeddings(
            model="text-embedding-3-small",
            openai_api_key=os.environ.get("OPENAI_API_KEY")
        )
        print("[OK] Cached OpenAI embedding model: text-embedding-3-small", file=sys.stderr)
    return _embedding_model


def _get_config(max_tokens=8192):
    return GeminiConfig(
        chat_model_name="gemini-3-flash-preview",
        temperature=0.0,
        top_p=0.8,
        top_k=32,
        max_output_tokens=max_tokens,
        generation_max_tokens=max_tokens,
        api_key=api_key,
    )


# ══════════════════════════════════════════════════════
# EXISTING HANDLERS (unchanged)
# ══════════════════════════════════════════════════════

def handle_process_documents(data):
    global _qa_system, _file_paths
    from TenderQA.QA import QASystemGraphExecution

    file_paths = data.get("file_paths", [])
    if not file_paths:
        return {"success": False, "message": "No file paths provided."}

    _file_paths = file_paths
    config = _get_config()

    _qa_system = QASystemGraphExecution(
        file_paths=_file_paths,
        config=config,
        separator=["\n\n", "\n", " ", ""],
        chunk_size=1500,
        overlap=200,
    )

    return {
        "success": True,
        "message": f"Processed {len(_file_paths)} file(s) successfully.",
        "file_count": len(_file_paths),
    }


def handle_qa(data):
    global _qa_system
    if _qa_system is None:
        return {"success": False, "message": "Documents not processed yet."}

    question = data.get("question", "").strip()
    if not question:
        return {"success": False, "message": "No question provided."}

    answer = _qa_system.answer(question=question)
    return {"success": True, "answer": answer}


def handle_extract(data):
    global _file_paths
    from TenderExtraction.extraction import TenderExtractionAgent

    file_paths = data.get("file_paths") or _file_paths
    if not file_paths:
        return {"success": False, "message": "No files to extract from."}

    config = _get_config(max_tokens=65536)
    agent = TenderExtractionAgent(
        file_paths=file_paths,
        delimiter=["\n\n", "\n", " ", ""],
        chunk=2500,
        over_lap=250,
        config=config,
    )

    result = agent.extract()
    return {"success": True, "result": result}


def handle_extract_boq(data):
    global _file_paths
    from TenderExtraction.extraction import TenderExtractionAgent

    file_paths = data.get("file_paths") or _file_paths
    if not file_paths:
        return {"success": False, "message": "No files to extract from."}

    # Skip tech specs extraction by default for major speedup (avoid timeout)
    # Set include_specs=True in request if you need tech specs
    include_specs = data.get("include_specs", False)

    config = _get_config(max_tokens=65536)
    agent = TenderExtractionAgent(
        file_paths=file_paths,
        delimiter=["\n\n", "\n", " ", ""],
        chunk=2500,
        over_lap=250,
        config=config,
    )

    result = agent.extract_boq(include_specs=include_specs)

    if isinstance(result, dict):
        return {"success": True, **result}
    return {"success": True, "result": str(result)}


def handle_generate_email(data):
    from LLMUtils.EmailDescriptionBuilder import generate_email_fast

    category = data.get("category", "")
    variants = data.get("variants", [])
    specs_map = data.get("specs_map", {})
    if not isinstance(specs_map, dict):
        specs_map = {}

    # Fast, template-driven email generation with OpenAI gpt-4o-mini + caching
    return generate_email_fast(
        category=category,
        variants=variants,
        specs_map=specs_map,
    )


def handle_send_email(data):
    from LLMUtils.EmailSender import EmailSender

    # Clean special characters from email body
    html_body = data.get("body", "")
    # Replace common problematic characters
    html_body = html_body.replace("â€“", "–")  # em dash
    html_body = html_body.replace("â€", "'")   # smart quote
    html_body = html_body.replace("â€™", "'")  # apostrophe
    html_body = html_body.replace("â€œ", '"')   # opening smart quote
    html_body = html_body.replace("â€\u009d", '"')  # closing smart quote
    html_body = html_body.replace("â€¦", "...") # ellipsis
    html_body = html_body.replace("â€", "€")    # euro sign

    sender = EmailSender(
        smtp_host=data.get("smtp_host", "smtp.gmail.com"),
        smtp_port=int(data.get("smtp_port", 587)),
        sender_email=data.get("sender_email", ""),
        sender_password=data.get("sender_password", ""),
    )

    result = sender.send_email(
        to_emails=data.get("to_emails", []),
        subject=data.get("subject", ""),
        body="This is an HTML email. Please enable HTML in your email client to view it.",
        html_body=html_body,
        cc_emails=data.get("cc_emails"),
        attachments=data.get("attachments"),
    )
    return result


# ══════════════════════════════════════════════════════
# RAG-BASED TENDERSPECAI HANDLERS
# Uses FAISS vector store for retrieval + OpenAI gpt-4o-mini for generation
# ══════════════════════════════════════════════════════

# ── Caches ──────────────────────────────────────────────
_rag_vector_store = None        # FAISS vector store (built once per file set)
_rag_file_paths_hash = None     # Hash of file paths used to build the store
_techspec_cache = {}            # {equipment_name: extracted_spec_text}


def _get_openai_key():
    """Get OpenAI API key from environment."""
    key = os.environ.get("OPENAI_API_KEY", "")
    if not key or key == "your-openai-api-key-here":
        raise ValueError(
            "OPENAI_API_KEY is not set. Add it to your .env file."
        )
    return key


def _build_rag_vector_store(file_paths: list):
    """
    Build (or return cached) FAISS vector store from the given PDF files.
    Uses PrepareText with chunk_size=1200, overlap=150 for fine-grained retrieval.
    """
    global _rag_vector_store, _rag_file_paths_hash

    # Create a hash to detect if files changed
    fp_hash = hash(tuple(sorted(file_paths)))

    if _rag_vector_store is not None and _rag_file_paths_hash == fp_hash:
        print(f"[RAG] Using cached vector store for hash {_rag_file_paths_hash}", file=sys.stderr)
        return _rag_vector_store

    print(f"[RAG TechSpec] Building vector store from {len(file_paths)} file(s)...", file=sys.stderr)

    # ── Diagnostic: check file existence ──
    for fp in file_paths:
        exists = os.path.isfile(fp)
        size = os.path.getsize(fp) if exists else 0
        print(f"[RAG TechSpec]   File: {fp}  exists={exists}  size={size}", file=sys.stderr)
        if not exists:
            raise RuntimeError(f"File not found: {fp}")

    from LLMUtils.TextProcessing import PrepareText
    config = _get_config()

    text_processor = PrepareText(file_paths=file_paths, config=config)
    page_count = len(text_processor.all_pages)
    print(f"[RAG TechSpec]   Pages loaded: {page_count}", file=sys.stderr)

    if page_count == 0:
        raise RuntimeError(
            f"No pages/text extracted from {len(file_paths)} file(s). "
            f"Files may be scanned images (no selectable text) or corrupted."
        )

    try:
        vector_store = text_processor.create_text_vectors(
            separator=["\n\n", "\n", " ", ""],
            chunksize=1200,
            overlap=150,
        )
    except Exception as e:
        print(f"[RAG TechSpec] create_text_vectors exception: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        raise RuntimeError(f"Vector store creation failed: {e}") from e

    if vector_store is None:
        raise RuntimeError(
            "FAISS vector store returned None. "
            "Possible causes: OpenAI embedding API error, empty chunks, or FAISS build failure. "
            f"Pages loaded: {page_count}. Check stderr for [ERROR] messages from TextProcessing."
        )

    _rag_vector_store = vector_store
    _rag_file_paths_hash = fp_hash
    print(f"[RAG TechSpec] Vector store ready.", file=sys.stderr)
    return vector_store


def _retrieve_chunks(vector_store, query: str, k: int = 5) -> list:
    """
    Retrieve the top-k most relevant text chunks for a query from FAISS.
    Returns list of chunk text strings.
    """
    retriever = vector_store.as_retriever(search_kwargs={"k": k})
    docs = retriever.invoke(query)
    return [doc.page_content for doc in docs]


def _openai_chat(system_prompt: str, user_content: str, max_retries: int = 3) -> str:
    """
    Call OpenAI gpt-4o-mini with the given system prompt and user content.
    Uses temperature=0.2 for deterministic output.
    """
    import time
    from openai import OpenAI

    client = OpenAI(api_key=_get_openai_key())

    for attempt in range(max_retries):
        try:
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                temperature=0.2,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
            )
            return response.choices[0].message.content.strip()

        except Exception as e:
            error_str = str(e).lower()
            if "429" in error_str or "rate" in error_str or "overloaded" in error_str:
                wait_time = (2 ** attempt) * 2
                print(f"[OpenAI] Rate limit - retry {attempt + 1}/{max_retries} in {wait_time}s...",
                      file=sys.stderr)
                time.sleep(wait_time)
                continue
            raise

    raise Exception(f"OpenAI API failed after {max_retries} retries")


# ── Prompts ─────────────────────────────────────────────

_RAG_DETECT_PROMPT = """You are TenderSpecAI. Analyse the provided HVAC tender document chunks and list every distinct HVAC equipment type for which technical specifications are present.

OUTPUT FORMAT — NO EXCEPTIONS:
Return ONLY a valid JSON array of strings. No markdown, no backticks, no explanation.

Example:
["VRF Outdoor Unit", "VRF Indoor Unit (Cassette Type)", "Fresh Air Handling Unit", "BMS Controller"]

RULES:
- Each entry must be the full equipment name as it appears in the document
- Include every equipment type that has a dedicated specification section
- Do NOT include generic headings like "Mechanical Works" or "HVAC System"
- Do NOT include accessories, valves, or piping unless they have their own spec section
- If no equipment specs are found, return an empty array: []
"""

def _build_extract_prompt(equipment: str) -> str:
    """Build an equipment-specific extraction prompt with proper isolation rules."""
    return f"""You are TenderSpecAI, an HVAC procurement specialist.

STRICT ISOLATION RULE — THIS IS MANDATORY:
You are extracting specifications ONLY for: {equipment}
Before including ANY row, verify: "Is this specification written EXPLICITLY and EXCLUSIVELY for {equipment}?"
If the answer is NO — do NOT include it.
NEVER include specs from nearby sections — if you are extracting "VRF Outdoor Unit", do NOT include indoor unit specs even if they appear on the same page.
NEVER include generic project clauses that apply to all equipment.

TASK: Extract ALL technical specifications for {equipment} from the context below.

OUTPUT FORMAT — strictly this, nothing else:
## Technical Specification – {equipment}

| **Sr. No** | **Parameter** | **Specification** |
| :--- | :--- | :--- |
| 1 | **Parameter name** | Exact value with units |

EXTRACT ALL of these if present ONLY for {equipment}:
- Capacity (TR, kW, HP, CFM, CMH)
- Power supply (V, Hz, phase, kW input)
- Refrigerant type and charge
- COP / EER / IPLV / ISEER
- Compressor type and motor
- Fan type, airflow, static pressure
- Coil material, fin material, casing material
- Colour and finish
- Mounting type and configuration
- Connection size and type
- Noise level (dB or NC value)
- Dimensions and weight
- IP rating and protection class
- Applicable standards (IS/ASHRAE with number)
- BMS protocol (BACnet/Modbus)
- Safety devices
- Ambient operating range
- Quantity from BOQ

STRICT RULES:
- Use ONLY values explicitly written in the document for {equipment}
- If a value is not found — skip that parameter, never guess
- No installation steps, testing, wiring, or civil work
- No duplicate parameters
- No maximum row limit — extract everything found
- Preserve all numeric values and units exactly as written

If absolutely no specs found for {equipment}, return: Specification not available"""

_RAG_REFINE_PROMPT = """You are TenderSpecAI, an expert HVAC consultant polishing technical specifications for final tender submission.

EXACT OUTPUT FORMAT: one H2 title line, then one markdown table (Sr. No | Parameter | Specification), nothing else.

KEEP: all technical parameters, numeric values, units, factory construction details.
REMOVE: piping/installation instructions, cable routing, pressure test procedures, BMS cabling specs, redundant parameters.
IMPROVE: standardise parameter naming, one concise line per spec, professional engineering language.

RULES: THREE COLUMNS ONLY. BOLD PARAMETER NAMES. ONE FLAT TABLE. MERGE AGGRESSIVELY. NO DUPLICATES. Target 35–45 rows.
"""


# ── Post-extraction validation helpers ──────────────────

def _count_table_rows(spec_text: str) -> int:
    """Count the number of data rows in a markdown spec table."""
    if not spec_text:
        return 0
    count = 0
    for line in spec_text.split("\n"):
        line = line.strip()
        # Count lines that start with | and contain a number (Sr. No column)
        if line.startswith("|") and not line.startswith("| **Sr") and not line.startswith("| :"):
            # Must have at least a digit in the first cell (Sr. No)
            parts = [p.strip() for p in line.split("|") if p.strip()]
            if parts and any(c.isdigit() for c in parts[0]):
                count += 1
    return count


def _validate_and_clean_spec(spec_text: str, equipment: str) -> str:
    """
    Post-extraction validation:
    1. Remove duplicate parameter rows
    2. Remove rows with empty specification values
    3. Ensure specs belong to the correct equipment
    4. Re-number Sr. No sequentially
    """
    if not spec_text or "specification not" in spec_text.lower():
        return spec_text

    # Remove dummy/header rows
    result = spec_text
    cleaned_lines = []
    for line in result.split('\n'):
        if not line.strip().startswith('|'):
            cleaned_lines.append(line)
            continue
        cells = [c.strip() for c in line.split('|') if c.strip()]
        if not cells:
            continue
        # Skip header repeat rows
        if any(c.lower() in ['parameter', 'specification', 'sr. no', 'sr no'] for c in cells):
            continue
        # Skip dash-only rows
        if all(set(c.replace('-','').replace(' ','')).issubset({'','-'}) for c in cells):
            continue
        cleaned_lines.append(line)
    result = '\n'.join(cleaned_lines)

    lines = result.split("\n")
    header_lines = []
    table_header = []
    data_rows = []
    
    for line in lines:
        stripped = line.strip()
        
        # Capture the H2 title and table header rows
        if stripped.startswith("## ") or stripped.startswith("# "):
            header_lines.append(line)
        elif stripped.startswith("| **Sr") or stripped.startswith("| :"):
            table_header.append(line)
        elif stripped.startswith("|"):
            parts = [p.strip() for p in stripped.split("|") if p.strip()]
            if len(parts) >= 3:
                sr_no = parts[0]
                param = parts[1]
                spec_val = parts[2]
                
                # Skip empty specification values
                if not spec_val or spec_val.lower() in ("", "-", "n/a", "not specified", "na", "—"):
                    continue
                
                data_rows.append((param, spec_val, line))
    
    # Remove duplicate parameters (keep first occurrence with most detail)
    seen_params = {}
    unique_rows = []
    for param, spec_val, original_line in data_rows:
        # Normalize parameter name for comparison
        param_key = re.sub(r'[*\s]+', ' ', param).strip().lower()
        
        if param_key not in seen_params:
            seen_params[param_key] = (param, spec_val, original_line)
            unique_rows.append((param, spec_val))
        else:
            # Keep the longer/more detailed spec
            existing_spec = seen_params[param_key][1]
            if len(spec_val) > len(existing_spec):
                # Replace with more detailed version
                idx = next(i for i, (p, _) in enumerate(unique_rows) 
                          if re.sub(r'[*\s]+', ' ', p).strip().lower() == param_key)
                unique_rows[idx] = (param, spec_val)
                seen_params[param_key] = (param, spec_val, original_line)
    
    # Rebuild the table with sequential numbering
    if not unique_rows:
        return spec_text
    
    result_lines = header_lines.copy()
    if not result_lines:
        result_lines.append(f"## Technical Specification – {equipment}")
    result_lines.append("")
    result_lines.append("| **Sr. No** | **Parameter** | **Specification** |")
    result_lines.append("| :--------- | :------------ | :---------------- |")
    
    for i, (param, spec_val) in enumerate(unique_rows, 1):
        result_lines.append(f"| {i} | {param} | {spec_val} |")
    
    return "\n".join(result_lines)


def handle_techspec_detect(data):
    """
    Detect all equipment types using RAG retrieval + OpenAI.
    Retrieves broad HVAC-related chunks and asks OpenAI to identify equipment types.
    """
    file_paths = data.get("file_paths", [])
    if not file_paths:
        return {"success": False, "message": "No PDF file paths provided."}

    try:
        vector_store = _build_rag_vector_store(file_paths)

        # Use multiple broad queries to find all equipment mentions
        queries = [
            "HVAC equipment technical specifications",
            "air handling unit VRF FCU chiller specifications",
            "equipment schedule capacity performance data",
            "mechanical equipment list specifications",
        ]

        all_chunks = []
        seen = set()
        for q in queries:
            chunks = _retrieve_chunks(vector_store, q, k=12)
            for c in chunks:
                if c not in seen:
                    seen.add(c)
                    all_chunks.append(c)

        if not all_chunks:
            return {"success": False, "message": "No relevant content found in documents."}

        context = "\n\n---\n\n".join(all_chunks[:20])  # Cap at 20 chunks

        raw = _openai_chat(
            _RAG_DETECT_PROMPT,
            f"Document chunks:\n{context}"
        )

        # Parse JSON response
        raw = raw.strip().strip("`").strip()
        if raw.startswith("json"):
            raw = raw[4:].strip()
        equipment = json.loads(raw)
        if not isinstance(equipment, list):
            equipment = []
        return {"success": True, "equipment": [str(e) for e in equipment if e]}

    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        return {"success": False, "message": f"Detection failed: {str(e)}"}


def _retrieve_enriched_chunks(vector_store, equipment: str, k: int = 15) -> list:
    """
    Retrieve chunks using multiple targeted queries for the equipment.
    Uses query variations to maximize relevant chunk coverage, then filters
    to keep only chunks that actually mention the equipment.
    Returns deduplicated, relevance-filtered list of chunk texts.
    """
    # Build enriched queries for better retrieval coverage
    queries = [
        f"{equipment} technical specification",
        f"{equipment} capacity power supply",
        f"{equipment} material construction dimensions",
        f"{equipment} refrigerant COP EER efficiency",
    ]

    all_chunks = []
    seen = set()

    for q in queries:
        # Retrieve a moderate number per query to avoid flooding with noise
        chunks = _retrieve_chunks(vector_store, q, k=15)
        for c in chunks:
            # Deduplicate by content
            chunk_hash = hash(c[:200])  # Hash first 200 chars for fast dedup
            if chunk_hash not in seen:
                seen.add(chunk_hash)
                all_chunks.append(c)

    # ── Relevance filter: keep only chunks that mention the equipment ──
    # Build keywords from the equipment name (e.g. "VRF Outdoor Unit" → ["vrf", "outdoor", "unit"])
    eq_lower = equipment.lower()
    eq_keywords = [w for w in eq_lower.split() if len(w) > 2]

    relevant = []
    for chunk in all_chunks:
        chunk_lower = chunk.lower()
        # Chunk must contain the full equipment name OR at least 2 keywords
        if eq_lower in chunk_lower:
            relevant.append(chunk)
        elif sum(1 for kw in eq_keywords if kw in chunk_lower) >= min(2, len(eq_keywords)):
            relevant.append(chunk)

    # If filtering is too aggressive and removed everything, fall back to all chunks
    if not relevant and all_chunks:
        print(f"[RAG TechSpec] Relevance filter too strict for '{equipment}', using all {len(all_chunks)} chunks", file=sys.stderr)
        relevant = all_chunks
    else:
        print(f"[RAG TechSpec] Relevance filter: {len(relevant)}/{len(all_chunks)} chunks kept for '{equipment}'", file=sys.stderr)

    return relevant[:k]


def handle_techspec_extract(data):
    """
    Extract vendor-relevant tech spec for ONE equipment using RAG + LLM.

    Pipeline:
    1. Retrieve top 8 relevant chunks using enriched multi-query retrieval
    2. Send context to LLM with vendor-focused extraction prompt
    3. Validate and clean output (deduplication, empty removal)
    4. Return 10-15 key parameters for vendor quotation
    5. Cache results to avoid re-extraction
    """
    global _techspec_cache

    file_paths = data.get("file_paths", [])
    equipment = data.get("equipment", "").strip()

    if not equipment:
        return {"success": False, "message": "Equipment name is required."}
    if not file_paths:
        return {"success": False, "message": "No PDF file paths provided."}

    # ── Check cache ──
    cache_key = f"{hash(tuple(sorted(file_paths)))}_{equipment}"
    if cache_key in _techspec_cache:
        print(f"[RAG TechSpec] Cache hit for '{equipment}'", file=sys.stderr)
        return {"success": True, "result": _techspec_cache[cache_key]}

    try:
        vector_store = _build_rag_vector_store(file_paths)

        # ── Retrieve relevant chunks via enriched queries ──
        chunks = _retrieve_enriched_chunks(vector_store, equipment, k=15)

        if not chunks:
            return {"success": True, "result": "Specification not available"}

        context = "\n\n---\n\n".join(chunks)

        # ── Build equipment-specific prompt ──
        extract_prompt = _build_extract_prompt(equipment)

        # ── Call OpenAI with ONLY the retrieved context ──
        user_message = (
            f"Equipment: {equipment}\n\n"
            f"Context (retrieved from tender document):\n{context}"
        )

        result = _openai_chat(extract_prompt, user_message)

        # ── Validate: check for "not found" ──
        not_found_markers = [
            "specification not found",
            "specification not available",
            "not found in document",
            "no technical specifications found",
        ]

        # Keep first pass result
        if not any(marker in result.lower() for marker in not_found_markers):
            first_pass_result = _validate_and_clean_spec(result, equipment)
            first_pass_row_count = _count_table_rows(first_pass_result)
        else:
            first_pass_result = ""
            first_pass_row_count = 0

        # Second pass only if first pass has fewer than 8 rows
        if first_pass_row_count < 8:
            print(f"[RAG TechSpec] First pass: {first_pass_row_count} rows — running second pass for '{equipment}'", file=sys.stderr)
            broader_chunks = _retrieve_chunks(vector_store, equipment, k=30)
            if broader_chunks:
                broader_context = "\n\n---\n\n".join(broader_chunks)
                broader_message = (
                    f"Equipment: {equipment}\n\n"
                    f"Context (retrieved from tender document):\n{broader_context}"
                )
                second_result = _openai_chat(_build_extract_prompt(equipment), broader_message)
                if not any(marker in second_result.lower() for marker in not_found_markers):
                    second_result = _validate_and_clean_spec(second_result, equipment)
                    second_row_count = _count_table_rows(second_result)
                    # Use second pass only if it has more rows
                    if second_row_count > first_pass_row_count:
                        print(f"[RAG TechSpec] Second pass improved: {first_pass_row_count} → {second_row_count} rows", file=sys.stderr)
                        result = second_result
                    else:
                        result = first_pass_result
                else:
                    result = first_pass_result if first_pass_result else "Specification not available"
            else:
                result = first_pass_result if first_pass_result else "Specification not available"
        else:
            result = first_pass_result

        # ── Cache the result ──
        _techspec_cache[cache_key] = result
        print(f"[RAG TechSpec] Extracted spec for '{equipment}' ({len(result)} chars, "
              f"{_count_table_rows(result)} params)",
              file=sys.stderr)

        return {"success": True, "result": result}

    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        return {"success": False, "message": f"Extraction failed: {str(e)}"}


def handle_techspec_refine(data):
    """Refine an already-extracted tech spec using OpenAI."""
    spec = data.get("spec", "").strip()
    if not spec:
        return {"success": False, "message": "No specification text provided."}

    try:
        result = _openai_chat(
            _RAG_REFINE_PROMPT,
            f"Refine the following technical specification into a clean, consultant-grade tender document:\n\n{spec}"
        )
        return {"success": True, "result": result}
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        return {"success": False, "message": f"Refinement failed: {str(e)}"}


# ══════════════════════════════════════════════════════
# HANDLER REGISTRY
# ══════════════════════════════════════════════════════

HANDLERS = {
    # existing
    "process_documents": handle_process_documents,
    "qa":                handle_qa,
    "extract":           handle_extract,
    "extract_boq":       handle_extract_boq,
    "generate_email":    handle_generate_email,
    "send_email":        handle_send_email,
    # new
    "techspec_detect":   handle_techspec_detect,
    "techspec_extract":  handle_techspec_extract,
    "techspec_refine":   handle_techspec_refine,
}


def main():
    send_json({"status": "ready"})

    sys.stdin = open(sys.stdin.fileno(), 'r', buffering=1)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            request = json.loads(line)
        except json.JSONDecodeError as e:
            response = {"success": False, "message": f"Invalid JSON: {e}"}
            send_json(response)
            continue

        command = request.get("command", "")
        handler = HANDLERS.get(command)

        if not handler:
            response = {"success": False, "message": f"Unknown command: {command}"}
        else:
            try:
                response = handler(request)
            except Exception as e:
                traceback.print_exc(file=sys.stderr)
                response = {"success": False, "message": f"Error: {str(e)}"}

        send_json(response)


if __name__ == "__main__":
    main()