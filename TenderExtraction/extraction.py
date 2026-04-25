from langgraph.graph import StateGraph, END
from LLMUtils.TextProcessing import PrepareText
from LLMUtils.LLMConfigs import GeminiConfig, ChatGoogleGENAI, AgentDocState, api_key
from LLMUtils.PromptClass import PromptTemplates
from LLMUtils.FileLoader import TenderFileLoader

import re
import os

def clean_markdown(text: str):
    """Remove Markdown symbols like *, #, and excessive formatting."""
    try:
        text = re.sub(r'^#+\s*', '', text, flags=re.MULTILINE)
        text = re.sub(r'\*+', '', text)
        text = re.sub(r'`+', '', text)
        text = re.sub(r'^[\-\*_]{3,}$', '', text, flags=re.MULTILINE)
        text = re.sub(r'^\|\s*-+\s*\|', '', text, flags=re.MULTILINE)
        text = re.sub(r'^\s*\|\s*:\?-+:?\s*\|\s*', '', text, flags=re.MULTILINE)
        return text.strip()
    except Exception as e:
        return str(e)


def extract_text(content):
    """Normalize LLM output into string."""
    if isinstance(content, list):
        return " ".join(
            item.get("text", "") for item in content if isinstance(item, dict)
        )
    return str(content)


# ================= EXTRACTION AGENT =================
class TenderExtractionAgent(PrepareText, ChatGoogleGENAI):
    """
    Structured Tender Information Extraction Agent.
    Supports both PDF and Excel files via unified PrepareText.
    """

    def __init__(self, file_paths=None, delimiter=None, chunk=None,
                 over_lap=None, config=None):

        PrepareText.__init__(self, file_paths=file_paths, config=config)
        ChatGoogleGENAI.__init__(self, config=config)

        self.vector_store = self.create_text_vectors(
            separator=delimiter,
            chunksize=chunk,
            overlap=over_lap
        )

    def summarize_tender(self, state):
        chunks = [page["text"] for page in getattr(self, "all_pages", [])]
        combined_text = "\n\n".join(chunks[:15])

        prompt = f"""
        Summarize the HVAC tender document.
        Include: Project scope, Major HVAC systems, Key specifications, Important requirements.
        Document: {combined_text}
        """
        response = self.llm.invoke(prompt)
        return response.content

    # ================= EXTRACTION NODE =================
    def extract_full_document(self, state: AgentDocState):
        """Extract structured information from full document."""
        try:
            if not getattr(self, "all_pages", []):
                return {
                    **state,
                    "messages": state["messages"] + [
                        "No content could be extracted from the uploaded files."
                    ]
                }

            full_content = "\n\n".join(
                page["text"] for page in self.all_pages
            )

            if not full_content.strip():
                return {
                    **state,
                    "messages": state["messages"] + [
                        "No text content could be extracted from the uploaded files."
                    ]
                }

            print(f"[Extraction] Total content length: {len(full_content)} characters")
            prompt = PromptTemplates.tender_extraction_prompt(context=full_content)
            response = self.llm.invoke(prompt)
            print(f"[Extraction] Response received: {len(response.content)} characters")

            return {**state, "messages": state["messages"] + [response.content]}

        except Exception as e:
            print(f"[ERROR] Extraction failed: {e}")
            import traceback
            traceback.print_exc()
            return {
                **state,
                "messages": state["messages"] + [f"Extraction failed: {str(e)}"]
            }

    # ================= BOQ EXTRACTION NODE =================
    def extract_boq_summary(self, state: AgentDocState):
        """Extract Bill of Quantities (BOQ) from full document."""
        try:
            if not getattr(self, "all_pages", []):
                return {
                    **state,
                    "messages": state["messages"] + [
                        "No content could be extracted from the uploaded files."
                    ]
                }

            boq_content = ""
            try:
                # Use k=100 to ensure no BOQ chunks are getting omitted due to size limits
                retriever = self.vector_store.as_retriever(search_kwargs={"k": 100})
                boq_docs = retriever.invoke(
                    "bill of quantities BOQ cost estimate rates price list"
                )
                boq_content = "\n\n".join([doc.page_content for doc in boq_docs])
                print(f"[BOQ Extraction] Found {len(boq_docs)} BOQ-related chunks")
            except Exception as e:
                print(f"[BOQ Extraction] Vector search unavailable, using full content: {e}")
                boq_content = "\n\n".join(page["text"] for page in self.all_pages)

            if not boq_content.strip():
                return {
                    **state,
                    "messages": state["messages"] + [
                        "No BOQ content could be extracted."
                    ]
                }

            print(f"[BOQ Extraction] Content length: {len(boq_content)} characters")

            # For Excel files, use a larger content window
            max_chars = 100000  # PDF default
            if any(f.lower().endswith(('.xlsx', '.xls')) for f in getattr(self, 'file_paths', [])):
                max_chars = 200000  # Excel BOQ needs more context
                print("[BOQ Extraction] Excel file detected - using extended content window")

            boq_content = boq_content[:max_chars]
            prompt = PromptTemplates.boq_extraction_prompt(context=boq_content)
            
            # Using a more capable model specifically for this section to prevent omitted items
            from langchain_google_genai import ChatGoogleGenerativeAI
            try:
                boq_llm = ChatGoogleGenerativeAI(
                    model="gemini-3-flash-preview",
                    temperature=0.0,
                    top_p=0.8,
                    top_k=32,
                    max_output_tokens=8192,
                    google_api_key=api_key,
                    max_retries=10  # Built-in retry for 503 UNAVAILABLE
                )
                print("[BOQ Extraction] Using gemini-3-flash-preview for faster extraction reliability")
                import time
                max_attempts = 5
                for attempt in range(max_attempts):
                    try:
                        response = boq_llm.invoke(prompt)
                        break
                    except Exception as inner_e:
                        if attempt == max_attempts - 1:
                            raise inner_e
                        wait_time = (2 ** attempt) * 2  # Longer wait: 2s, 4s, 8s, 16s, 32s
                        print(f"[BOQ Extraction API Spike] 503 error caught. Retrying in {wait_time}s... ({inner_e})")
                        time.sleep(wait_time)
            except Exception as llm_e:
                print(f"[BOQ Extraction] Fallback to default LLM due to: {llm_e}")

                # Retry for default LLM too
                import time
                for attempt in range(max_attempts):
                    try:
                        response = self.llm.invoke(prompt)
                        break
                    except Exception as final_e:
                        if attempt == max_attempts - 1:
                            raise final_e
                        wait_time = (2 ** attempt) * 2
                        print(f"[BOQ Extraction Fallback Spike] 503 error caught. Retrying in {wait_time}s... ({final_e})")
                        time.sleep(wait_time)
                
            print(f"[BOQ Extraction] Response: {len(response.content)} characters")

            # Fix 3: If Gemini response is too short, retry with OpenAI gpt-4o
            # Handle response.content being a list (AIMessage with multiple parts)
            if isinstance(response.content, list):
                boq_response = "".join([part.text if hasattr(part, 'text') else str(part) for part in response.content])
            else:
                boq_response = str(response.content)

            if len(boq_response) < 100:
                print("[BOQ Extraction] Gemini response too short — retrying with OpenAI gpt-4o")
                try:
                    from openai import OpenAI
                    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
                    # Use boq_content (the truncated content) instead of undefined full_content
                    response = client.chat.completions.create(
                        model="gpt-4o",
                        temperature=0.1,
                        max_tokens=16000,
                        messages=[
                            {"role": "system", "content": prompt},
                            {"role": "user", "content": boq_content[:150000]}
                        ]
                    )
                    boq_response = response.choices[0].message.content.strip()
                    print(f"[BOQ Extraction] OpenAI fallback response: {len(boq_response)} characters")
                except Exception as oai_err:
                    print(f"[BOQ Extraction] OpenAI fallback failed: {oai_err}")

            return {**state, "messages": state["messages"] + [boq_response]}

        except Exception as e:
            print(f"[ERROR] BOQ Extraction failed: {e}")
            import traceback
            traceback.print_exc()
            return {
                **state,
                "messages": state["messages"] + [f"BOQ Extraction failed: {str(e)}"]
            }

    # ================= GRAPH BUILDERS =================
    def build_graph(self):
        graph = StateGraph(AgentDocState)
        graph.add_node("extract", self.extract_full_document)
        graph.set_entry_point("extract")
        graph.add_edge("extract", END)
        return graph

    def build_boq_graph(self):
        graph = StateGraph(AgentDocState)
        graph.add_node("extract_boq", self.extract_boq_summary)
        graph.set_entry_point("extract_boq")
        graph.add_edge("extract_boq", END)
        return graph

    # ================= EXECUTION =================
    def extract(self):
        initial_state = {
            "messages": [], "document_chunks": [], "partial_summaries": [],
            "strategy": "", "needs_refinement": False, "reasoning": ""
        }
        try:
            graph_executor = self.build_graph().compile()
            final_state = graph_executor.invoke(initial_state)

            if not final_state.get("messages"):
                return "No output was generated. Please check your uploaded files."

            final_output = extract_text(final_state["messages"][-1])
            return final_output if final_output.strip() else \
                "Extraction completed but no content was returned."

        except Exception as e:
            print(f"[ERROR] Extract execution failed: {e}")
            import traceback
            traceback.print_exc()
            return f"Extraction failed: {str(e)}"

    # ================= SPEC RETRIEVAL (FIXED) =================
    def fetch_specs_for_categories(self, grouped: dict, include_specs: bool = True) -> dict:
        """
        For each product category, extract per-variant technical specifications
        using TechnicalSpecExtractor (Full Document Search + Gemini logic).

        Args:
            grouped: {category: [variants]} from group_boq_items()
            include_specs: If False, skip slow tech specs extraction to avoid timeout
        """
        # Skip specs extraction if not needed - huge speedup for email generation
        if not include_specs:
            print("[Specs] Skipping tech specs extraction (include_specs=False) for faster processing")
            return {}

        from LLMUtils.TechnicalSpecExtractor import TechnicalSpecExtractor

        if not self.llm:
            print("[Specs] LLM not available — skipping spec retrieval")
            return {}

        full_document_text = "\n\n".join(page["text"] for page in getattr(self, "all_pages", []))
        
        if not full_document_text.strip():
            print("[Specs] No text extracted from PDFs.")
            return {}

        # Use gemini-3-flash-preview explicitly for massive speedup to prevent timeouts
        # since it loops over many variants with the full document text.
        from langchain_google_genai import ChatGoogleGenerativeAI
        try:
            fast_llm = ChatGoogleGenerativeAI(
                model="gemini-3-flash-preview",
                temperature=0.0,
                top_p=0.8,
                top_k=32,
                max_output_tokens=8192,
                google_api_key=api_key,
                max_retries=10  # Built-in retry for 503 UNAVAILABLE spikes
            )
            extractor = TechnicalSpecExtractor(fast_llm, api_key)
            print("[Specs] Using gemini-3-flash-preview for faster specs extraction")
        except Exception as e:
            print(f"[Specs] Fallback to default LLM due to: {e}")
            extractor = TechnicalSpecExtractor(self.llm, api_key)
        
        # We skip low-value categories before extracting
        skip_categories = {
            "Testing & Commissioning",
            "Civil / Structural Work",
            "General Equipment",
        }

        # Also skip categories that are just numbers (like "1.0", "2.0", "65+", etc.)
        def is_valid_category(cat: str) -> bool:
            cat_stripped = cat.strip()
            # Skip if it's empty
            if not cat_stripped:
                return False
            # Skip if purely numeric (e.g., "1.0", "2.0", "20+")
            import re
            if re.match(r'^[0-9.\-+]+$', cat_stripped):
                return False
            return True

        filtered_grouped = {
            k: v for k, v in grouped.items() if k not in skip_categories and is_valid_category(k)
        }
        
        print(f"[Specs] Using TechnicalSpecExtractor to extract specs from full document text...")
        specs = extractor.extract_all_specs(filtered_grouped, full_document_text, refine=True)
        return specs

    # ================= BOQ EXECUTION =================
    def extract_boq(self, include_specs: bool = True):
        """
        Execute BOQ extraction and run it through the normalization pipeline.
        Attaches per-variant technical specs via strict RAG retrieval.

        Args:
            include_specs: If False, skip tech specs extraction to avoid timeout
                           (major speedup for email-only workflows)

        Returns:
            {
                "raw_output":       str,
                "items":            list,
                "grouped":          dict,   # {category: [variants]}
                "specs":            dict,   # {category: {variant_name: spec_text}}
                "display_markdown": str,
                "email_text":       str,
                "error":            bool,
                "message":          str,
            }
        """
        from LLMUtils.BOQProcessor import process_boq_text

        initial_state = {
            "messages": [], "document_chunks": [], "partial_summaries": [],
            "strategy": "", "needs_refinement": False, "reasoning": ""
        }

        try:
            graph_executor = self.build_boq_graph().compile()
            final_state = graph_executor.invoke(initial_state)

            if not final_state.get("messages"):
                return {
                    "error": True,
                    "message": "No BOQ output generated. Check if document contains BOQ.",
                    "raw_output": "", "items": [], "grouped": {}, "specs": {},
                    "display_markdown": "_No BOQ items found._", "email_text": "",
                }

            raw_output = extract_text(final_state["messages"][-1])

            if not raw_output.strip():
                return {
                    "error": True,
                    "message": "BOQ extraction completed but no content returned.",
                    "raw_output": "", "items": [], "grouped": {}, "specs": {},
                    "display_markdown": "_No BOQ items found._", "email_text": "",
                }

            processed = process_boq_text(raw_output)

            print(f"[BOQ] Parsed {len(processed['items'])} items → "
                  f"{len(processed['grouped'])} categories")

            # Fetch per-variant specs using strict isolation
            specs = self.fetch_specs_for_categories(processed["grouped"], include_specs=include_specs)

            return {
                "error": False,
                "message": "OK",
                "raw_output": raw_output,
                "items": processed["items"],
                "grouped": processed["grouped"],
                "specs": specs,
                "display_markdown": processed["markdown"],
                "email_text": processed.get("email_text", ""),
            }

        except Exception as e:
            print(f"[ERROR] BOQ Extract execution failed: {e}")
            import traceback
            traceback.print_exc()
            return {
                "error": True,
                "message": f"BOQ Extraction failed: {str(e)}",
                "raw_output": "", "items": [], "grouped": {}, "specs": {},
                "display_markdown": f"_Extraction error: {str(e)}_",
                "email_text": "",
            }


# ========================== MAIN ==========================
if __name__ == "__main__":

    config = GeminiConfig(
        chat_model_name="gemini-3-flash-preview",
        temperature=0.0,
        top_p=0.8,
        top_k=32,
        max_output_tokens=65536,
        generation_max_tokens=65536,
        api_key=api_key
    )

    folder = "Tenders"
    file_paths = TenderFileLoader.load_files(folder) if os.path.isdir(folder) else []
    separator = ["\n\n", "\n", " ", ""]
    chunk_size = 1500
    overlap = 250

    agent = TenderExtractionAgent(
        file_paths=file_paths,
        delimiter=separator,
        chunk=chunk_size,
        over_lap=overlap,
        config=config
    )

    result = agent.extract()

    print("\n================= EXTRACTED TENDER INFORMATION =================\n")

    if isinstance(result, dict):
        for key, value in result.items():
            print(f"\n--- {key.upper()} ---\n")
            if isinstance(value, str):
                print(clean_markdown(value))
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        print(f"\nCategory: {item.get('category')}")
                        for make in item.get("makes", []):
                            print(f"- {make}")
                    else:
                        print(clean_markdown(str(item)))
    else:
        print(clean_markdown(str(result)))