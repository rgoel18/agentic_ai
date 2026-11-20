from dotenv import load_dotenv
load_dotenv()

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
import os

prompt = ChatPromptTemplate.from_template("Write a haiku of about 100 lines about: {topic}")
model = ChatOpenAI(
    model="openai/gpt-oss-120b",
    temperature=0.7,
    api_key=os.environ["GROQ_API_KEY"],
    base_url="https://api.groq.com/openai/v1",
)
parser = StrOutputParser()
chain = prompt | model | parser

result = chain.invoke({"topic": "nature"})
print(f"Response:[{result}]")
print()

# Debug: look at the raw message without the parser
raw = (prompt | model).invoke({"topic": "nature"})
print("--- raw AIMessage ---")
print("content:", repr(raw.content))
print("additional_kwargs keys:", list(raw.additional_kwargs.keys()))
print("response_metadata:", raw.response_metadata)
