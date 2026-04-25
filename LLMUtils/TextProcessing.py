import pdfplumber
from concurrent.futures import ThreadPoolExecutor, as_completed
from textwrap import dedent
import re
import pandas as pd
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from LLMUtils.LLMConfigs import EmbeddingModel
import cleantext
import os
from LLMUtils.FileLoader import TenderFileLoader



# ========================== PDF CACHE ==================================
# Module-level cache: stores extracted pages per absolute file path.
# Avoids redundant parsing when the same file is loaded multiple times.
_pdf_cache = {}


# ========================== FILE UTILITIES ============================

def _extract_single_page(page_tuple):
    """
    Worker function for parallel page extraction.
    Accepts (page_index, pdfplumber_page) and returns a dict or None.
    Uses x_tolerance=1, y_tolerance=1 for speed-tuned extraction.
    """
    idx, page = page_tuple
    try:
        text = page.extract_text(x_tolerance=1, y_tolerance=1)
        if text and text.strip():           # skip empty pages early
            return {"page_number": idx + 1, "text": text}
    except Exception:
        pass
    return None


class ReadFile:
    """
    Utility to read text from PDFs and Excel files.
    Uses pdfplumber with parallel page processing and caching.
    """

    @classmethod
    def read_pdf_pages(cls, file_path: str):
        """
        Reads PDF page-wise and preserves page numbers.

        Optimisations applied:
          1. pdfplumber instead of PyPDF2 (more accurate, single library)
          2. File-level cache — repeated calls for the same file return instantly
          3. Parallel page extraction via ThreadPoolExecutor
          4. Empty pages skipped early (no downstream processing)
          5. Faster extraction with x_tolerance=1, y_tolerance=1

        Returns:
            List of dicts: [{"page_number": int, "text": str}, ...]
        """
        abs_path = os.path.abspath(file_path)

        # ── Cache hit ────────────────────────────────────────
        if abs_path in _pdf_cache:
            cached = _pdf_cache[abs_path]
            print(f"[Cache HIT] {os.path.basename(file_path)} — "
                  f"{len(cached)} pages returned from cache.")
            return cached

        # ── Cache miss — extract with parallel processing ───
        try:
            with pdfplumber.open(abs_path) as pdf:
                total_pages = len(pdf.pages)

                if total_pages == 0:
                    print(f"PDF has 0 pages: {os.path.basename(file_path)}")
                    _pdf_cache[abs_path] = []
                    return []

                # For small PDFs (< 8 pages) sequential is faster
                # due to thread-pool overhead.
                if total_pages < 8:
                    pages = []
                    for i, page in enumerate(pdf.pages):
                        result = _extract_single_page((i, page))
                        if result:
                            pages.append(result)
                else:
                    # Parallel extraction — cap workers to avoid
                    # excessive memory on very large PDFs.
                    max_workers = min(total_pages, 8)
                    pages = []
                    with ThreadPoolExecutor(max_workers=max_workers) as executor:
                        futures = {
                            executor.submit(_extract_single_page, (i, page)): i
                            for i, page in enumerate(pdf.pages)
                        }
                        results = [None] * total_pages
                        for future in as_completed(futures):
                            idx = futures[future]
                            results[idx] = future.result()

                    # Preserve original page order and drop None entries
                    pages = [r for r in results if r is not None]

            # ── Store in cache ───────────────────────────────
            _pdf_cache[abs_path] = pages
            print(f"Loaded {len(pages)} pages from "
                  f"{os.path.basename(file_path)} ({total_pages} total).")
            return pages

        except Exception as e:
            print(f"Error reading PDF file '{file_path}': {e}")
            return []

    @classmethod
    def read_excel_sheets(cls, file_path: str):
        """
        Reads all sheets from an Excel file and converts each sheet
        into a text page (similar to PDF pages) for unified processing.
        Reads ALL columns (including numeric) so BOQ data is captured.
        """
        try:
            file_name = os.path.basename(file_path)

            # Determine engine
            if file_path.lower().endswith(".xls"):
                engine = "xlrd"
            else:
                engine = "openpyxl"

            # Read all sheets with dtype=str to capture everything
            sheets = pd.read_excel(file_path, sheet_name=None, engine=engine, dtype=str)
            print(f"[Excel] Reading: {file_name} — {len(sheets)} sheet(s): {list(sheets.keys())}")

            pages = []
            page_num = 1

            for sheet_name, df in sheets.items():

                # Skip completely empty sheets
                if df.empty:
                    print(f"[Excel]   Sheet '{sheet_name}' is empty — skipping")
                    continue

                # Drop rows/columns that are entirely NaN
                df = df.dropna(how="all")
                df = df.dropna(axis=1, how="all")
                df = df.reset_index(drop=True)

                if df.empty:
                    print(f"[Excel]   Sheet '{sheet_name}' has no data after cleanup — skipping")
                    continue

                # Clean column names
                clean_cols = []
                for i, col in enumerate(df.columns):
                    try:
                        is_na = pd.isna(col)
                    except (TypeError, ValueError):
                        is_na = False

                    col_str = str(col).strip()
                    if is_na or col_str.startswith("Unnamed") or col_str.isdigit() or col_str == "":
                        clean_cols.append(f"Col_{i+1}")
                    else:
                        clean_cols.append(col_str)
                df.columns = clean_cols

                # Build text representation of this sheet
                lines = []
                lines.append(f"===== EXCEL FILE: {file_name} | SHEET: {sheet_name} =====")
                lines.append(f"Columns: {' | '.join(df.columns)}")
                lines.append("-" * 80)

                # Detect BOQ sheet
                col_lower = [c.lower() for c in df.columns]
                is_boq_sheet = any(k in ' '.join(col_lower) for k in ['description', 'qty', 'unit', 'rate', 'amount', 'item', 'quantity'])

                row_count = 0
                if is_boq_sheet:
                    # Output as pipe-separated table for better LLM parsing
                    lines.append('| ' + ' | '.join(df.columns) + ' |')
                    lines.append('|' + '---|' * len(df.columns))
                    for _, row in df.iterrows():
                        cells = [str(row[col]).strip() if pd.notna(row[col]) and str(row[col]).strip() != '' else '' for col in df.columns]
                        if any(c for c in cells):
                            lines.append('| ' + ' | '.join(cells) + ' |')
                            row_count += 1
                else:
                    # Existing row format for non-BOQ sheets
                    for row_index, row in df.iterrows():
                        row_parts = []
                        for col in df.columns:
                            value = row[col]
                            if pd.notna(value) and str(value).strip() != "" and str(value).strip().lower() != "nan":
                                row_parts.append(f"{col}: {str(value).strip()}")

                        if row_parts:
                            lines.append(f"[Row {row_index + 1}] " + " | ".join(row_parts))
                            row_count += 1

                print(f"[Excel]   Sheet '{sheet_name}': {row_count} data rows, {len(df.columns)} columns (BOQ: {is_boq_sheet})")

                # Split into pages of max 200 rows to prevent BOQ item loss
                MAX_ROWS_PER_PAGE = 200
                data_lines = [l for l in lines if l.startswith('[Row') or l.startswith('|')]
                header_lines = [l for l in lines if not l.startswith('[Row') and not l.startswith('|')]

                if len(data_lines) <= MAX_ROWS_PER_PAGE:
                    sheet_text = "\n".join(lines)
                    pages.append({
                        "page_number": page_num,
                        "text": sheet_text
                    })
                    page_num += 1
                else:
                    # Split into batches
                    for batch_start in range(0, len(data_lines), MAX_ROWS_PER_PAGE):
                        batch = data_lines[batch_start:batch_start + MAX_ROWS_PER_PAGE]
                        page_lines = header_lines + batch
                        sheet_text = "\n".join(page_lines)
                        pages.append({
                            "page_number": page_num,
                            "text": sheet_text
                        })
                        page_num += 1

            print(f"[Excel] Total: {len(pages)} sheet(s) extracted from {file_name}")
            return pages

        except Exception as e:
            print(f"[ERROR] Reading Excel file '{file_path}': {e}")
            import traceback
            traceback.print_exc()
            return []


# ========================== TEXT CHUNKING ============================

class TextChunks:
    """
    Handles splitting text into smaller chunks for LLM/embedding processing.
    """
    text_splitter = None

    @classmethod
    def initialize(cls, separator=None, chunksize=None, overlap=None):
        try:
            cls.text_splitter = RecursiveCharacterTextSplitter(
                separators=separator,
                chunk_size=chunksize,
                chunk_overlap=overlap
            )
            print(f"Text splitter initialized (chunk={chunksize}, overlap={overlap})")
            return cls.text_splitter
        except Exception as e:
            print(f"Failed to initialize text splitter: {e}")
            cls.text_splitter = None


# ========================== VECTOR STORE ============================

class Vectors:
    """
    Handles generating vector embeddings and storing them in FAISS.
    """
    embeddings = None

    @classmethod
    def initialize(cls, config=None):
        try:
            cls.embeddings = EmbeddingModel(config=config).embeddings
            if cls.embeddings:
                print(f"Embedding model loaded successfully.")
            else:
                print("Embedding model failed to load.")
            return cls.embeddings
        except Exception as e:
            print(f"Failed to initialize embeddings: {e}")
            cls.embeddings = None

    @classmethod
    def generate_vectors_from_documents(cls, chunks=None):
        try:
            if cls.embeddings is None:
                print("Embedding model not initialized.")
                return None
            if not chunks:
                print("No chunks provided for vector generation.")
                return None

            return FAISS.from_documents(
                chunks,
                embedding=cls.embeddings,
                normalize_L2=True
            )
        except Exception as e:
            print(f"Error generating vectors: {e}")
            import traceback
            traceback.print_exc()
            raise


# ========================== PREPARE TEXT ============================

class PrepareText:
    """
    Reads, cleans, chunks, and vectorizes MULTIPLE files (PDF + Excel).
    Automatically detects file type and processes accordingly.
    """

    EXCEL_EXTENSIONS = ('.xls', '.xlsx')
    PDF_EXTENSIONS = ('.pdf',)

    def __init__(self, file_paths, config=None, api_key: str = None):
        try:
            if file_paths is None:
                file_paths = []
            if isinstance(file_paths, str):
                file_paths = [file_paths]

            self.file_paths = file_paths
            self.config = config
            self.api_key = api_key

            self.all_pages = []

            for file_path in self.file_paths:
                ext = os.path.splitext(file_path)[1].lower()

                if ext in self.PDF_EXTENSIONS:
                    pages = ReadFile.read_pdf_pages(file_path=file_path)
                    for page in pages:
                        page["source"] = file_path
                    self.all_pages.extend(pages)
                    print(f"[PDF] Loaded {len(pages)} page(s) from {os.path.basename(file_path)}")

                elif ext in self.EXCEL_EXTENSIONS:
                    pages = ReadFile.read_excel_sheets(file_path=file_path)
                    for page in pages:
                        page["source"] = file_path
                    self.all_pages.extend(pages)
                    print(f"[Excel] Loaded {len(pages)} sheet(s) from {os.path.basename(file_path)}")

                else:
                    print(f"[WARNING] Unsupported file type: {file_path} (extension: '{ext}')")

            print(f"Total pages/sheets loaded from all files: {len(self.all_pages)}")

        except Exception as e:
            print(f"Error initializing PrepareText: {e}")
            import traceback
            traceback.print_exc()
            self.all_pages = []

    def clean_data(self, text):
        try:
            return cleantext.clean(
                text,
                lowercase=False,
                punct=False,
                extra_spaces=True
            )
        except Exception:
            return text

    def detect_section(self, text):
        """
        Extracts all possible section headings from a page.
        Returns list of detected headings in order.
        """
        try:
            section_patterns = [
                r'^\d+(\.\d+)+\s+[A-Z][A-Z0-9\s\-\(\)&]+$',
                r'^\d+\.?\s+[A-Z][A-Z0-9\s\-\(\)&]+$',
                r'^Clause\s+\d+.*',
                r'^[A-Z][A-Z0-9\s\-\(\)&]{5,}$'
            ]

            sections = []
            lines = text.split("\n")

            for line in lines:
                line = line.strip()

                for pattern in section_patterns:
                    if re.match(pattern, line):
                        sections.append(line)
                        break

            return sections if sections else None

        except Exception as e:
            print(f"Error detecting section: {e}")
            return None

    def get_chunks(self, chunk_size=1200, overlap=200, separator=None):

        splitter = TextChunks.initialize(
            separator=separator,
            chunksize=chunk_size,
            overlap=overlap
        )

        final_docs = []

        for page in self.all_pages:

            original_text = page["text"]
            cleaned_text = self.clean_data(original_text)
            detected_sections = self.detect_section(original_text)

            splits = splitter.split_text(cleaned_text)

            for j, chunk in enumerate(splits):

                metadata = {
                    "page": page["page_number"],
                    "source": page["source"],
                    "file_name": os.path.basename(page["source"]),
                    "section": detected_sections,
                    "chunk_id": f"{page['source']}_p{page['page_number']}_c{j}"
                }

                final_docs.append(
                    Document(
                        page_content=chunk,
                        metadata=metadata
                    )
                )

        print(f"Created {len(final_docs)} chunks from all files.")
        return final_docs

    def create_text_vectors(self, separator=None, chunksize=1000, overlap=100):

        Vectors.initialize(config=self.config)

        chunks = self.get_chunks(
            chunk_size=chunksize,
            overlap=overlap,
            separator=separator
        )
        
        vectors = Vectors.generate_vectors_from_documents(chunks=chunks)

        if vectors:
            print("Vector store successfully created.")
        else:
            print("Vector store creation failed.")

        return vectors


# ========================== PREPARE EXCEL ============================

class PrepareExcel:
    """
    Reads, cleans, chunks, and vectorizes MULTIPLE Excel files.
    """

    def __init__(self, file_paths, config=None, api_key: str = None):

        if isinstance(file_paths, str):
            file_paths = [file_paths]

        self.file_paths = file_paths
        self.config = config
        self.api_key = api_key

        self.raw_text = ""
        self.process_all_excels()

    def process_all_excels(self):

        all_text = []

        for file_path in self.file_paths:

            try:
                file_name = os.path.basename(file_path)
                print(f"[Excel] Reading: {file_name}")

                # Determine engine
                if file_path.lower().endswith(".xls"):
                    engine = "xlrd"
                else:
                    engine = "openpyxl"

                # Read all sheets
                sheets = pd.read_excel(file_path, sheet_name=None, engine=engine, dtype=str)
                print(f"[Excel]   Found {len(sheets)} sheet(s): {list(sheets.keys())}")

                for sheet_name, df in sheets.items():

                    print(f"[Excel]   Processing sheet '{sheet_name}' ({df.shape[0]} rows x {df.shape[1]} cols)")

                    # Skip completely empty sheets
                    if df.empty:
                        print(f"[Excel]   Sheet '{sheet_name}' is empty - skipping")
                        continue

                    # Drop rows that are entirely NaN/empty
                    df = df.dropna(how="all")
                    # Drop columns that are entirely NaN/empty
                    df = df.dropna(axis=1, how="all")
                    # Reset index so row numbers are sequential
                    df = df.reset_index(drop=True)

                    if df.empty:
                        print(f"[Excel]   Sheet '{sheet_name}' has no data after cleanup - skipping")
                        continue

                    # Clean column names
                    clean_cols = []
                    for i, col in enumerate(df.columns):
                        try:
                            is_na = pd.isna(col)
                        except (TypeError, ValueError):
                            is_na = False

                        col_str = str(col).strip()
                        if is_na or col_str.startswith("Unnamed") or col_str.isdigit() or col_str == "":
                            clean_cols.append(f"Col_{i+1}")
                        else:
                            clean_cols.append(col_str)
                    df.columns = clean_cols

                    all_text.append(f"\n\n===== FILE: {file_name} | SHEET: {sheet_name} =====\n")

                    # Output column headers
                    header_line = " | ".join(df.columns)
                    all_text.append(f"Columns: {header_line}")
                    all_text.append("-" * 80)

                    # Detect BOQ sheet
                    col_lower = [c.lower() for c in df.columns]
                    is_boq_sheet = any(k in ' '.join(col_lower) for k in ['description', 'qty', 'unit', 'rate', 'amount', 'item', 'quantity'])

                    # Read ALL columns and ALL rows
                    row_count = 0
                    if is_boq_sheet:
                        # Output as pipe-separated table for better LLM parsing
                        all_text.append('| ' + ' | '.join(df.columns) + ' |')
                        all_text.append('|' + '---|' * len(df.columns))
                        for _, row in df.iterrows():
                            cells = [str(row[col]).strip() if pd.notna(row[col]) and str(row[col]).strip() != '' else '' for col in df.columns]
                            if any(c for c in cells):
                                all_text.append('| ' + ' | '.join(cells) + ' |')
                                row_count += 1
                    else:
                        # Existing row format for non-BOQ sheets
                        for row_index, row in df.iterrows():
                            row_parts = []

                            for col in df.columns:
                                value = row[col]
                                # Include non-null, non-empty values
                                if pd.notna(value) and str(value).strip() != "" and str(value).strip().lower() != "nan":
                                    row_parts.append(f"{col}: {str(value).strip()}")

                            if row_parts:
                                formatted_row = f"[Row {row_index + 1}] " + " | ".join(row_parts)
                                all_text.append(formatted_row)
                                row_count += 1

                    print(f"[Excel]   Sheet '{sheet_name}': extracted {row_count} data rows, {len(df.columns)} columns (BOQ: {is_boq_sheet})")

            except Exception as e:
                print(f"[ERROR] Processing Excel {file_path}: {e}")
                import traceback
                traceback.print_exc()

        self.raw_text = "\n".join(all_text)
        print(f"[Excel] Total text extracted: {len(self.raw_text)} characters")

    def clean_data(self):
        return cleantext.clean(
            self.raw_text,
            lowercase=False,
            punct=False,
            extra_spaces=True
        )

    def get_chunks(self, separator=None, chunksize=1000, overlap=100):

        splitter = TextChunks.initialize(
            separator=separator,
            chunksize=chunksize,
            overlap=overlap
        )

        splits = splitter.split_text(self.clean_data())

        documents = [
            Document(
                page_content=chunk,
                metadata={
                    "source": "multiple_excel_files",
                    "chunk_id": f"excel_chunk_{i}"
                }
            )
            for i, chunk in enumerate(splits)
        ]

        print(f"Created {len(documents)} chunks from multiple Excel files.")
        return documents

    def create_text_vectors(self, separator=None, chunksize=1000, overlap=100):

        Vectors.initialize(config=self.config)

        vectors = Vectors.generate_vectors_from_documents(
            chunks=self.get_chunks(separator, chunksize, overlap)
        )

        if vectors:
            print("Vector store successfully created for multiple Excel files.")
        else:
            print("Vector store creation failed.")

        return vectors


# ========================== MAIN ============================

if __name__ == "__main__":

    from LLMUtils.LLMConfigs import ChatGoogleGENAI, GeminiConfig, QAState, api_key

    config = GeminiConfig(
        chat_model_name="gemini-3-flash-preview",
        temperature=0,
        top_p=0.8,
        top_k=32,
        max_output_tokens=6000,
        generation_max_tokens=8192,
        api_key=api_key
    )

    folder = "Tenders"
    file_paths = TenderFileLoader.load_files(folder) if os.path.isdir(folder) else []

    # Process PDFs
    text_processor = PrepareText(file_paths=file_paths, config=config, api_key=api_key)
    pdf_vectors = text_processor.create_text_vectors(
        chunksize=1500,
        overlap=250,
        separator=["\n\n", "\n", " ", ""]
    )

    print(pdf_vectors)