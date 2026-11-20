"""
Section1 Project: Smaert Q&A bot
A production ready Question answering bot with structures output using langchain
"""

from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from typing import List
from dotenv import load_dotenv
from langsmith import Client, traceable
import os

load_dotenv()

# -- Langsmith Cofiguration
if os.getenv("LANGSMITH_API_KEY"):
    os.environ.setdefault("LANGSMITH_TRACING", "true")
    os.environ.setdefault("LANGSMITH_PROJECT", "SMART Q&A BOT Project")
    print(
        f"LANGSMITH tracing is enabled. - Project:{os.getenv('LANGSMITH_PROJECT')}"
    )

# Schema Definition
class QAResponse(BaseModel):
    answer: str = Field(description="the answer to the users question")
    confidence: str = Field(description="Confidence level: high, medium, low")
    reasoning: str = Field(description="reasoning behind the answer provided")
    follow_up_questions: List[str] = Field(
        description="A list of followup questions realted to the topic",
        default_factory=list
    )
    sources_needed: bool = Field(
        description="Indicates whether sources are needed for the answers",
        default=False
    )

class SmartQABot:
    def __init__(
            self,
            model_name: str = "openai/gpt-oss-120b",
            temperature: float = 0.3
        ):
        self.model = ChatOpenAI(
        model=model_name,
        temperature=temperature,
        api_key=os.environ["GROQ_API_KEY"],
        base_url="https://api.groq.com/openai/v1").with_structured_output(QAResponse)

        self.prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    """You are a knowledgable Q7A assistant
                    Your guidelines:
                    - Answer questions accurately and concisely 
                    - be honest about uncertainity - set confidence level to low if not sure
                    - Provide clear reasoning for your answers
                    - suggest relevant followup qustions
                    - Indicate if external sources would help
                    Always respond with accurate, helpful information.""",
                ),
                ("human","{question}")
            ]
        )
        self.chain = self.prompt | self.model

    @traceable(name="ask_question", run_type="chain")
    def ask(self, question: str) -> QAResponse:
        try:
            return self.chain.invoke({"question": question})
        except Exception as e:
            return QAResponse(
                answer="I'm sorry, I couldn't process your question at this time",
                confidence="Low",
                reasoning=str(e),
                follow_up_questions=["could you please try again later"],
                sources_needed=True
            )

    def ask_batch(self, questions: List[str]) -> List[QAResponse]:
        """Ask multiple questions in parallel."""
        inputs = [{"question": question} for question in questions]
        return self.chain.batch(inputs)

# demo usage
def demo_qa_bot():
    bot = SmartQABot()

    questions = [
        "What is the capital of france?",
        "Explain the theory of relativity,",
        "How does photosynthesis work?"
    ]
    print("=" * 60)
    print("Smart QA bot demo")
    print("=" * 60)

    for question in questions:
        response = bot.ask(question)
        print(f"Question:{question}")
        print(f"Answer:{response.answer}")
        print(f"Confidence:{response.confidence}")
        print(f"Reasoning:{response.reasoning}")
        print(f"Follow up Questions:{response.follow_up_questions}")
        print(f"Sources Needed:{response.sources_needed}")
        print("-" * 60)

@traceable(name="error_handling_demo", run_type="chain")
def demo_error_handling():
    '''demo error handling'''
    bot = SmartQABot()

    print("=" * 60)
    print("Error Handling demo")
    print("=" * 60)

    long_question = "what is" + "very"*100 + "important?"

    response = bot.ask(long_question)
    print(f"Handled gracefully {response.confidence}")

@traceable(name="batch_demo", run_type="chain")
def demo_batch_processing():
    bot = SmartQABot()
    questions = [
        "What is python?",
        "What is Javascript?",
        "What is Rust?"
    ]

    print("\n" + "=" * 60)
    print("Batch Processing Demo")
    print("=" * 60)

    responses = bot.ask_batch(questions)

    for q,r in zip(questions,responses):
        print(f"\n{q}")
        print(f" -> {r.answer[:100]}...")
        print(f" Confidence {r.confidence}")

if __name__ == "__main__":
    try:
        demo_qa_bot()
        demo_batch_processing()
        demo_error_handling()

    finally:
        #Client().flush()
        pass




    

    
