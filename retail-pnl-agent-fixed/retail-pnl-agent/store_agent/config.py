import os

PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT", "")
LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
GOLD = os.getenv("GOLD_DATASET", "retail_gold")
MODEL = os.getenv("AGENT_MODEL", "gemini-2.5-flash")
POLICY_DATA_STORE = os.getenv("POLICY_DATA_STORE", "store-policies-ds")
MAX_BYTES_BILLED = int(os.getenv("MAX_BYTES_BILLED", str(1 * 1024**3)))  # 1 GB cost guard per query


def table(name: str) -> str:
    """Fully-qualified, back-ticked table/view name (constants only, never user input)."""
    return f"`{PROJECT_ID}.{GOLD}.{name}`"
