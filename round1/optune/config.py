import os
from pathlib import Path


def _load_dotenv():
    p = Path(__file__).resolve().parent.parent / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

AGNES_API_KEY = os.environ.get("AGNES_API_KEY", "")
AGNES_BASE_URL = os.environ.get("AGNES_BASE_URL", "https://apihub.agnes-ai.com/v1")
AGNES_MODEL = os.environ.get("AGNES_MODEL", "agnes-3.0-flash")
AGNES_IMAGE_MODEL = os.environ.get("AGNES_IMAGE_MODEL", "agnes-image-2.5-flash")

# Provider switch. "agnes" is the product and the default. "groq" / "nvidia" are TEMPORARY DEV BACKENDS
# (OpenAI-compatible) used only to exercise the live path before an Agnes key exists. Their numbers are never results.
DEV_PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
    "nvidia": ("https://integrate.api.nvidia.com/v1", "meta/llama-3.3-70b-instruct"),
}
PROVIDER = os.environ.get("OPTUNE_PROVIDER", "agnes").strip().lower() or "agnes"
if PROVIDER != "agnes" and PROVIDER not in DEV_PROVIDERS:
    raise ValueError(f"OPTUNE_PROVIDER must be agnes, groq or nvidia (got {PROVIDER!r})")
DEV_LLM_API_KEY = os.environ.get("DEV_LLM_API_KEY", "")
DEV_LLM_MODEL = os.environ.get("DEV_LLM_MODEL", "")


def llm_settings(provider=None):
    """(provider, base_url, model, api_key) for the chat API. Agnes settings are untouched when provider=agnes."""
    p = provider or PROVIDER
    if p == "agnes":
        return "agnes", AGNES_BASE_URL, AGNES_MODEL, AGNES_API_KEY
    url, model = DEV_PROVIDERS[p]
    return p, url, DEV_LLM_MODEL or model, DEV_LLM_API_KEY


def is_dev(provider=None):
    return (provider or PROVIDER) != "agnes"


def dev_warning(provider=None):
    return f"DEV BACKEND ({provider or PROVIDER}) - NOT AGNES, NOT A RESULT"


MOCK = os.environ.get("OPTUNE_MOCK", "0") == "1"
MAX_ATTEMPTS = int(os.environ.get("OPTUNE_MAX_ATTEMPTS", "3"))
RPM = int(os.environ.get("OPTUNE_RPM", "20"))
RUNS_DIR = Path(os.environ.get("OPTUNE_RUNS_DIR", Path(__file__).resolve().parent.parent / "runs"))
