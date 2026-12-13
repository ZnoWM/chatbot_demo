import os

from openai import OpenAI

MODEL = "databricks-meta-llama-3-3-70b-instruct"


def get_client():
    return OpenAI(
        api_key=os.environ["DATABRICKS_TOKEN"],
        base_url=f"{os.environ['DATABRICKS_HOST']}/serving-endpoints",
    )


def stream_llm_response(messages):
    client = get_client()
    stream = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        stream=True,
    )
    for chunk in stream:
        content = chunk.choices[0].delta.content
        if content:
            yield content
