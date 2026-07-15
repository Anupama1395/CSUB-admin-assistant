import json
import pickle
import re
from pathlib import Path

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from llm import LLMError, generate_answer, llm_enabled


CHUNKS_FILE = Path("data/processed/chunks.json")
VECTORIZER_FILE = Path("data/vectorstore/vectorizer.pkl")
MATRIX_FILE = Path("data/vectorstore/tfidf_matrix.pkl")
EMBEDDINGS_FILE = Path("data/vectorstore/embeddings.npy")

# Hybrid scoring: weight on semantic similarity vs TF-IDF keyword overlap.
# Semantic captures paraphrases/synonyms; TF-IDF anchors exact terms like
# "Form 105", "GRASP", or "PI" that embeddings can blur.
SEMANTIC_WEIGHT = 0.7

# Confidence/gating thresholds are calibrated per scoring mode, because
# hybrid (normalized cosine) and raw TF-IDF scores live on different scales.
THRESHOLDS = {
    "tfidf":  {"evidence": 0.05, "high": 0.10},
    "hybrid": {"evidence": 0.18, "high": 0.32},
}


def load_rag():
    if not CHUNKS_FILE.exists() or not VECTORIZER_FILE.exists() or not MATRIX_FILE.exists():
        raise FileNotFoundError("Run python ingest.py first.")

    chunks = json.loads(CHUNKS_FILE.read_text(encoding="utf-8"))

    with open(VECTORIZER_FILE, "rb") as f:
        vectorizer = pickle.load(f)

    with open(MATRIX_FILE, "rb") as f:
        tfidf_matrix = pickle.load(f)

    embeddings = None
    if EMBEDDINGS_FILE.exists():
        try:
            loaded = np.load(EMBEDDINGS_FILE)
            # Guard against a stale embeddings file that doesn't match chunks.
            if loaded.shape[0] == len(chunks):
                embeddings = loaded
        except Exception:  # noqa: BLE001
            embeddings = None

    return chunks, vectorizer, tfidf_matrix, embeddings


def _score_question(question, vectorizer, tfidf_matrix, embeddings):
    """Return (combined_scores, mode). Uses hybrid semantic+TF-IDF when
    embeddings are available and loadable, otherwise TF-IDF only."""
    tfidf_scores = cosine_similarity(
        vectorizer.transform([question]), tfidf_matrix
    ).flatten()

    if embeddings is None:
        return tfidf_scores, "tfidf"

    try:
        from embeddings import embed_query
        query_vec = embed_query(question)
        # Embeddings are L2-normalized, so dot product == cosine similarity.
        semantic_scores = embeddings @ query_vec
    except Exception:  # noqa: BLE001
        # Any failure in the embedding path degrades safely to TF-IDF.
        return tfidf_scores, "tfidf"

    combined = SEMANTIC_WEIGHT * semantic_scores + (1 - SEMANTIC_WEIGHT) * tfidf_scores
    return combined, "hybrid"


def retrieve(question, top_k=5):
    chunks, vectorizer, tfidf_matrix, embeddings = load_rag()

    scores, mode = _score_question(question, vectorizer, tfidf_matrix, embeddings)

    top_indices = scores.argsort()[::-1][:top_k]

    results = []
    seen = set()

    for idx in top_indices:
        chunk = chunks[idx]

        # Avoid duplicate citations from duplicate files.
        key = (chunk.get("document_name"), chunk.get("text")[:120])
        if key in seen:
            continue
        seen.add(key)

        results.append({
            "score": float(scores[idx]),
            "score_mode": mode,
            "chunk_id": chunk.get("chunk_id"),
            "text": chunk.get("text"),
            "document_name": chunk.get("document_name"),
            "page_number": chunk.get("page_number"),
            "section": chunk.get("section")
        })

    return results


def evidence_is_strong(results, threshold=None):
    if not results:
        return False

    if threshold is None:
        mode = results[0].get("score_mode", "tfidf")
        threshold = THRESHOLDS.get(mode, THRESHOLDS["tfidf"])["evidence"]

    return results[0]["score"] >= threshold


def clean_text(text):
    text = " ".join(text.split())
    return text


def find_sentence_containing(text, keywords):
    text = clean_text(text)
    sentences = re.split(r"(?<=[.!?])\s+|•|\n", text)

    matches = []
    for sentence in sentences:
        lower = sentence.lower()
        if any(keyword.lower() in lower for keyword in keywords):
            sentence = sentence.strip()
            if len(sentence) > 20:
                matches.append(sentence)

    return matches


def answer_grant_routing(results):
    return (
        "For a **grant-funded student hire**, the routing is:\n\n"
        "**Department → Supervisor → PI → Chair/Director → NSME Dean's Office Review → "
        "Dean → Assigned Grant Analyst → AVP GRASP → Payroll → CHRS.**\n\n"
        "The key difference for grant-funded hires is that the **Principal Investigator (PI) signature is required**, "
        "and the packet then routes through the assigned Grant Analyst and AVP GRASP before Payroll."
    )


def answer_incomplete_packet(results):
    return (
        "If signatures, chartfields, or funding information are incomplete or incorrect, the packet should be "
        "**returned to the originating department** for correction before it continues through approval routing."
    )


def answer_background_check(results):
    return (
        "A background check is required **only** if the student is being considered for a position where a background "
        "check is required by law, or if the student will access **Level 1 confidential data**. If a background check is "
        "required, the department should coordinate with Human Resources."
    )


def answer_hours(results):
    return (
        "For student assistants, the documents state that allowable hours are generally **20 cumulative hours per week "
        "for on-campus jobs while school is in session** and **40 hours per week during breaks**. Final scheduling and "
        "payroll rules should be confirmed with the appropriate office."
    )


def answer_form_use(results):
    return (
        "**Form 105** is used for **new student assistant hires**. "
        "**Form 108** is used for **continuing student hires**."
    )


def generic_answer(question, results):
    top_text = clean_text(results[0]["text"])

    # Keep generic response short for demo.
    return (
        "Based on the approved documents, the most relevant information is:\n\n"
        f"{top_text[:700]}...\n\n"
        "This answer is based only on retrieved document evidence."
    )


def _keyword_answer(question, results):
    """Original rule-based answer composer. Used as the fallback when the LLM
    is disabled or unavailable."""
    q = question.lower()

    if "grant" in q and ("routing" in q or "route" in q or "approval" in q):
        return answer_grant_routing(results)
    if "incomplete" in q or "missing" in q or "incorrect" in q:
        return answer_incomplete_packet(results)
    if "background check" in q:
        return answer_background_check(results)
    if "hour" in q or "hours" in q or "work" in q:
        return answer_hours(results)
    if "form" in q and ("new" in q or "continuing" in q or "use" in q):
        return answer_form_use(results)
    return generic_answer(question, results)


def _citation_preview(text, limit=400):
    """A short, clean snippet of a source passage for the citation preview."""
    snippet = clean_text(text or "")
    if len(snippet) > limit:
        snippet = snippet[:limit].rstrip() + "…"
    return snippet


def build_answer(question, results, history=None):
    if not results:
        return {
            "answer": "I do not have enough supporting information in the approved documents to answer this reliably.",
            "citations": [],
            "confidence": "low",
            "answer_source": "none",
        }

    # Prefer the LLM (grounded generation) when enabled; fall back to the
    # rule-based composer on any misconfiguration or API error.
    answer = None
    answer_source = "rules"
    if llm_enabled():
        try:
            answer = generate_answer(question, results, history=history)
            answer_source = "llm"
        except LLMError:
            answer = None

    if answer is None:
        answer = _keyword_answer(question, results)

    answer += (
        "\n\nThis is informational only. Final hiring, payroll, eligibility, or legal decisions "
        "must be confirmed by the appropriate office."
    )

    citations = []
    for r in results[:3]:
        citations.append({
            "document_name": r["document_name"],
            "page_number": r["page_number"],
            "section": r["section"],
            "score": round(r["score"], 3),
            "preview": _citation_preview(r.get("text")),
        })

    mode = results[0].get("score_mode", "tfidf")
    high_threshold = THRESHOLDS.get(mode, THRESHOLDS["tfidf"])["high"]

    return {
        "answer": answer,
        "citations": citations,
        "confidence": "high" if results[0]["score"] >= high_threshold else "medium",
        "answer_source": answer_source,
    }
