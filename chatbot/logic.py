from mlflow.deployments import get_deploy_client

MODEL = "databricks-meta-llama-3-3-70b-instruct"


def get_client():
    return get_deploy_client("databricks")


def stream_llm_response(messages):
    client = get_client()
    for chunk in client.predict_stream(
        endpoint=MODEL,
        inputs={"messages": messages},
    ):
        content = chunk["choices"][0]["delta"].get("content")
        if content:
            yield content
