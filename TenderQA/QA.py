from LLMUtils.LLMConfigs import ChatGoogleGENAI, GeminiConfig, QAState, api_key
from langgraph.graph import StateGraph, END
from LLMUtils.PromptClass import PromptManager
from LLMUtils.TextProcessing import PrepareText
from LLMUtils.FileLoader import TenderFileLoader

# ========================== QASYSTEM ============================


class QASystem(PrepareText, ChatGoogleGENAI):
    """
    Agentic RAG system
    """

    def __init__(self, file_paths: list, config=None,
                 separator=None, chunk_size=None, overlap=None):

        try:

            # Load documents
            PrepareText.__init__(self, file_paths=file_paths, config=config)

            # Initialize LLM
            ChatGoogleGENAI.__init__(self, config=config)

            # Create embeddings
            self.vector_store = self.create_text_vectors(
                separator=separator,
                chunksize=chunk_size,
                overlap=overlap
            )

            # Retriever
            self.retriever = None
            if self.vector_store is not None:
                self.retriever = self.vector_store.as_retriever(
                    search_kwargs={"k": 40}
                )

            print("Agentic QA System initialized")

        except Exception as e:
            print(f"Error initializing QASystem: {e}")
            self.vector_store = None
            self.retriever = None

    # -------------------------------------------------------------
    # RETRIEVE CHUNKS
    # -------------------------------------------------------------

    def retrieve_chunks(self, state: QAState):

        try:

            if self.retriever is None:
                return state

            docs = self.retriever.invoke(state["question"])

            state["retrieved_chunks"] = [
                doc.page_content for doc in docs
            ]

            return state

        except Exception as e:
            print(f"Error retrieving chunks: {e}")
            return state

    # -------------------------------------------------------------
    # NORMALIZE LLM OUTPUT
    # -------------------------------------------------------------

    def normalize_llm_output(self, content):

        if isinstance(content, str):
            return content

        if isinstance(content, list):

            texts = []

            for item in content:

                if isinstance(item, str):
                    texts.append(item)

                elif isinstance(item, dict):

                    if "text" in item:
                        texts.append(item["text"])
                    else:
                        texts.append(str(item))

                else:
                    texts.append(str(item))

            return " ".join(texts)

        return str(content)

    # -------------------------------------------------------------
    # ANSWER QUESTION
    # -------------------------------------------------------------

    def answer_questions(self, state: QAState):

        try:

            if not self.llm:
                return state

            # default prompt
            if not state.get("prompt_type"):
                state["prompt_type"] = "key_word_extraction"

            prompt_manager = PromptManager()
            prompt_template = prompt_manager.get_prompt(
                state["prompt_type"]
            )

            if not prompt_template:
                return state

            context = "\n\n".join(state["retrieved_chunks"])

            prompt = prompt_template.format(
                context=context,
                question=state["question"]
            )

            response = self.llm.invoke(prompt)

            if response:
                state["answer"] = self.normalize_llm_output(
                    response.content
                )

            return state

        except Exception as e:
            print(f"Error answering question: {e}")
            return state

    # -------------------------------------------------------------
    # VERIFY ANSWER
    # -------------------------------------------------------------

    def verify_answer(self, state: QAState):

        try:

            prompt_manager = PromptManager()
            prompt_template = prompt_manager.get_prompt(
                "verification_prompt"
            )

            context = "\n\n".join(state["retrieved_chunks"])

            prompt = prompt_template.format(
                context=context,
                question=state["question"]
            )

            response = self.llm.invoke(prompt)

            verification_text = self.normalize_llm_output(
                response.content
            ).lower()

            if "not supported" in verification_text or "not found" in verification_text:

                state["answer"] = (
                    "The document does not provide sufficient evidence "
                    "to answer this question."
                )

            return state

        except Exception as e:
            print(f"Error verifying answer: {e}")
            return state

    # -------------------------------------------------------------
    # AGENT DECISION
    # -------------------------------------------------------------

    def agent_think(self, state: QAState):

        try:

            question = state["question"].lower()

            # retrieve step
            if not state["retrieved_chunks"]:
                state["next_action"] = "retrieve"
                return state

            # answer step
            if not state["answer"]:

                if any(word in question for word in [
                    "what", "who", "define", "list",
                    "when", "where"
                ]):

                    state["prompt_type"] = "key_word_extraction"

                else:
                    state["prompt_type"] = "chain_of_thoughts"

                state["next_action"] = "answer"
                return state

            # verify once
            if not state["verified"]:

                state["next_action"] = "verify"
                state["verified"] = True
                return state

            state["next_action"] = "end"
            return state

        except Exception as e:
            print(e)
            return state


# ========================== GRAPH EXECUTION ============================

class QASystemGraphExecution(QASystem):

    def __init__(self, file_paths: list, config=None,
                 separator=None, chunk_size=None, overlap=None):

        super().__init__(
            file_paths=file_paths,
            config=config,
            separator=separator,
            chunk_size=chunk_size,
            overlap=overlap
        )

    # -------------------------------------------------------------
    # BUILD GRAPH
    # -------------------------------------------------------------

    def build_graph(self):

        graph = StateGraph(QAState)

        graph.add_node("agent", self.agent_think)
        graph.add_node("retrieve", self.retrieve_chunks)
        graph.add_node("answer_node", self.answer_questions)
        graph.add_node("verify", self.verify_answer)

        graph.set_entry_point("agent")

        graph.add_conditional_edges(
            "agent",
            lambda state: state["next_action"],
            {
                "retrieve": "retrieve",
                "answer": "answer_node",
                "verify": "verify",
                "end": END
            }
        )

        graph.add_edge("retrieve", "agent")
        graph.add_edge("answer_node", "agent")
        graph.add_edge("verify", "agent")

        return graph

    # -------------------------------------------------------------
    # EXECUTE GRAPH
    # -------------------------------------------------------------

    def answer(self, question: str):

        try:

            graph_executor = self.build_graph().compile()

            initial_state: QAState = {
                "question": question,
                "retrieved_chunks": [],
                "answer": "",
                "prompt_type": None,
                "next_action": None,
                "verified": False
            }

            result = graph_executor.invoke(initial_state)

            return result.get("answer", "")

        except Exception as e:
            print(f"Error executing graph: {e}")
            return ""


# ========================== MAIN EXECUTION ============================

if __name__ == "__main__":

    try:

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

        file_paths = TenderFileLoader.load_files(folder)

        question = input("Ask your question here: ")

        qa_system = QASystemGraphExecution(
            file_paths=file_paths,
            config=config,
            separator=["\n\n", "\n", " ", ""],
            chunk_size=1500,
            overlap=200
        )

        answer = qa_system.answer(question)

        print("\nQuestion:", question)
        print("Answer:", answer)

    except Exception as e:
        print(f"Error in main execution: {e}")