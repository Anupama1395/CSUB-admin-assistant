# embeddings.py
#
# Thin wrapper around a local sentence-transformers model used for semantic
# search. Isolated here so both ingest.py (encoding the corpus) and rag.py
# (encoding queries) share one model choice, and so the rest of the app can
# degrade gracefully to TF-IDF if the library or model is unavailable.

from functools import lru_cache

import numpy as np


# Small, fast, well-tested model (~90 MB). 384-dim embeddings.
# Swapping this string for e.g. a Bedrock Titan wrapper later keeps callers
# unchanged. Keep ingest and query encoding on the SAME model.
DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def embeddings_available() -> bool:
    """True if sentence-transformers can be imported in this environment."""
    try:
        import sentence_transformers  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


@lru_cache(maxsize=2)
def _get_model(model_name: str = DEFAULT_MODEL):
    # Imported lazily so importing this module never forces torch to load.
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model_name)


def embed_texts(texts, model_name: str = DEFAULT_MODEL) -> np.ndarray:
    """Encode a list of texts into L2-normalized embeddings (cosine = dot)."""
    model = _get_model(model_name)
    vectors = model.encode(
        list(texts),
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return np.asarray(vectors, dtype=np.float32)


def embed_query(text: str, model_name: str = DEFAULT_MODEL) -> np.ndarray:
    """Encode a single query string into one normalized embedding vector."""
    return embed_texts([text], model_name)[0]
