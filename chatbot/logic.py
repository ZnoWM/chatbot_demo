from mlflow.deployments import get_deploy_client

MODEL = "databricks-meta-llama-3-3-70b-instruct"

SYSTEM_PROMPT = (
    "You are a Databricks assistant. You help users interact with Databricks objects: "
    "describing, selecting, and manipulating catalogs, schemas, tables, clusters, jobs, "
    "notebooks, and other Databricks resources. Be concise and precise. "
    "When referencing Databricks objects, use their full qualified names where relevant."
)


def get_client():
    return get_deploy_client("databricks")


def stream_llm_response(messages):
    client = get_client()
    full_messages = [{"role": "system", "content": SYSTEM_PROMPT}] + list(messages)
    for chunk in client.predict_stream(
        endpoint=MODEL,
        inputs={"messages": full_messages},
    ):
        content = chunk["choices"][0]["delta"].get("content")
        if content:
            yield content
