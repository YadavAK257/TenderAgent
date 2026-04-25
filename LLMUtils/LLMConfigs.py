from pydantic import BaseModel
from typing import List, Optional
from typing import Annotated
import pandas as pd
from typing_extensions import TypedDict
from langchain_openai import OpenAIEmbeddings
import google.generativeai as genai
from langchain_google_genai import ChatGoogleGenerativeAI 
import os
# Loading the API key using lod_dotenv
from dotenv import load_dotenv

# Load variables from .env
load_dotenv()

# Loading the API key
api_key = os.getenv("GOOGLE_API_KEY")

# Configuring Google Generative AI module with the provided API key
genai.configure(api_key=api_key)



# ========================== GEMINI CONFIG ============================

class GeminiConfig:
    """
    Stores all parameters for Gemini models (Chat & Embeddings).
    """
    def __init__(
        self,
        chat_model_name: str,
        temperature: float,
        top_p: float,
        top_k: int,
        max_output_tokens: int,
        generation_max_tokens: int,
        api_key: str = None,
        embedding_model_name: str = None
    ):
        self.chat_model_name = chat_model_name
        self.temperature = temperature
        self.top_p = top_p
        self.top_k = top_k
        self.max_output_tokens = max_output_tokens
        self.generation_max_tokens = generation_max_tokens
        self.api_key = api_key  # optional, for Gemini API calls
        
class ChatGoogleGENAI:
    """
    Wrapper for LangChain Gemini Chat model.
    """

    def __init__(self, config: GeminiConfig):

        try:

            self.config = config

            self.llm = ChatGoogleGenerativeAI(
                model=config.chat_model_name,
                temperature=config.temperature,
                top_p=config.top_p,
                top_k=config.top_k,
                max_output_tokens=config.max_output_tokens,
                google_api_key=config.api_key
            )

            print("[OK] Gemini Chat model initialized:", config.chat_model_name)

        except Exception as e:

            print("[ERROR] Failed to initialize Gemini model:", e)
            self.llm = None


# ===================== Document Summarization states =============
# Agent to decide the flow 
class AgentDocState(TypedDict):
    messages: Annotated[list, "add_messages"]
    document_chunks: list
    partial_summaries: list
    strategy: str              
    needs_refinement: bool
    reasoning: str


# ========================== QA STATE ============================

class QAState(TypedDict):
    question: str
    retrieved_chunks: List[str]
    answer: str
    prompt_type: Optional[str]
    next_action: Optional[str]
    verified: bool

# ========================== Excel Processing State ============================
class ExcelAgentState(TypedDict, total=False):
    question: str
    dataframe: pd.DataFrame
    documents: List[str]
    retrieved_docs: str
    intent: str
    tool_output: str
    final_answer: str

# ========================== GEMINI MODELS ============================

class GeminiModel:
    """Generic Gemini model wrapper using Google Generative AI SDK."""
    def __init__(self, config: GeminiConfig):
        try:
            genai.configure(api_key=config.api_key)
            self.config = config
            self.model = genai.GenerativeModel(self.config.chat_model_name)
            self.generation_config = genai.GenerationConfig(
                temperature=self.config.temperature,
                top_p=self.config.top_p,
                top_k=self.config.top_k,
                max_output_tokens=self.config.generation_max_tokens,
            )
        except Exception as e:
            print(f"Error initializing GeminiModel: {e}")
            self.model = None
            self.generation_config = None

class GeminiChatModel(GeminiModel):
    """Wrapper to start a Gemini chat session."""
    def __init__(self, config: GeminiConfig):
        super().__init__(config)
        try:
            self.chat = self.model.start_chat() if self.model else None
        except Exception as e:
            print(f"Error initializing GeminiChatModel: {e}")
            self.chat = None

class EmbeddingModel:
    _cached_embeddings = None  # Class-level singleton cache

    def __init__(self, config=None):
        try:
            if EmbeddingModel._cached_embeddings is not None:
                self.embeddings = EmbeddingModel._cached_embeddings
                return
            openai_key = os.getenv("OPENAI_API_KEY")
            self.embeddings = OpenAIEmbeddings(
                model="text-embedding-3-small",
                openai_api_key=openai_key
            )
            EmbeddingModel._cached_embeddings = self.embeddings
            print("[OK] OpenAI embedding model loaded: text-embedding-3-small")
        except Exception as e:
            print("[ERROR] Error initializing EmbeddingModel:", e)
            self.embeddings = None


if __name__ == "__main__":

    pass