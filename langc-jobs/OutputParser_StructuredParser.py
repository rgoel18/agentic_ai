from langchain_core.prompts import(
    ChatPromptTemplate,
    FewShotChatMessagePromptTemplate,
    MessagesPlaceholder
)

from langchain_core.messages import(
    SystemMessage,
    HumanMessage,
    AIMessage
)

from langchain_openai import ChatOpenAI
from dotenv import load_dotenv
from langchain_core.output_parsers import StrOutputParser
from langchain.chat_models import init_chat_model
load_dotenv()

parser = StrOutputParser()
prompt = ChatPromptTemplate.from_template("Write a short poem about {topic}.")

llm = init_chat_model(
model="openai/gpt-oss-120b",
temperature=0,
streaming=True,
model_provider="groq",
max_retries=3
)

chain = prompt | llm | parser
response = chain.invoke({"topic": "animal"})

print(response)
print(type(response))

# JSONOUTPUTPARSER OUTPUT PARSER DEMO
from langchain_core.output_parsers import JsonOutputParser
parser = JsonOutputParser()
prompt = ChatPromptTemplate.from_template("Return a JSON object with 'name' and 'age' for:  {description}.")

chain = prompt | llm | parser

result = chain.invoke({"description":"25 year old developer named Alex"})
print(result)

# PYDANTICOUTPUTPARSER OUTPUT PARSER DEMO
from langchain_core.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field

class Person(BaseModel):
    name: str = Field( description="The Person's name")
    age: int = Field( description="The Person's age")
    occupation: str = Field(description="The persons occupation")

parser = PydanticOutputParser(pydantic_object=Person)
prompt = ChatPromptTemplate.from_template("Return a JSON object with 'name', 'age' and 'occupation' for:  {description}."
).partial(format_instructions=parser.get_format_instructions())

chain = prompt | llm | parser
result = chain.invoke({"description":"A 30 year old artist named Maria"})
print(f"Response:{result}")

#Structured Output
class MovieReview(BaseModel):
    title:str
    review:str =Field(description="A brief review of the movie")
    rating:int

structured_model = llm.with_structured_output(MovieReview)
result = structured_model.invoke("Review:Inception is a mind bending thriller. 9/10")
print(result)
