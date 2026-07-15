import os

# Prevent the macOS duplicate-OpenMP crash (torch + scikit-learn). Must be set
# before numpy / scikit-learn / torch import. See app.py for the full note.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from pypdf import PdfReader
from docx import Document
from sklearn.feature_extraction.text import TfidfVectorizer


RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
VECTOR_DIR = Path("data/vectorstore")

CHUNKS_FILE = PROCESSED_DIR / "chunks.json"
VECTORIZER_FILE = VECTOR_DIR / "vectorizer.pkl"
MATRIX_FILE = VECTOR_DIR / "tfidf_matrix.pkl"
EMBEDDINGS_FILE = VECTOR_DIR / "embeddings.npy"
EMBEDDINGS_META_FILE = VECTOR_DIR / "embeddings_meta.json"


def split_text(text, chunk_size=900, overlap=150):
    text = " ".join(str(text).split())
    chunks = []
    start = 0

    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end - overlap

    return chunks


def extract_pdf(path):
    chunks = []
    try:
        reader = PdfReader(str(path))
        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            for chunk in split_text(text):
                chunks.append({
                    "document_name": path.name,
                    "page_number": i + 1,
                    "section": "PDF page",
                    "text": chunk
                })
    except Exception as e:
        print(f"Could not parse PDF {path.name}: {e}")
    return chunks


def extract_docx(path):
    chunks = []
    try:
        doc = Document(str(path))
        text = "\n".join([p.text for p in doc.paragraphs if p.text.strip()])
        for chunk in split_text(text):
            chunks.append({
                "document_name": path.name,
                "page_number": None,
                "section": "DOCX document",
                "text": chunk
            })
    except Exception as e:
        print(f"Could not parse DOCX {path.name}: {e}")
    return chunks


def extract_xlsx(path):
    chunks = []
    try:
        xls = pd.ExcelFile(path)
        for sheet in xls.sheet_names:
            df = pd.read_excel(path, sheet_name=sheet)
            text = df.to_string(index=False)
            for chunk in split_text(text):
                chunks.append({
                    "document_name": path.name,
                    "page_number": None,
                    "section": f"Spreadsheet sheet: {sheet}",
                    "text": chunk
                })
    except Exception as e:
        print(f"Could not parse XLSX {path.name}: {e}")
    return chunks


def extract_txt_md(path):
    chunks = []
    try:
        text = path.read_text(errors="ignore")
        for chunk in split_text(text):
            chunks.append({
                "document_name": path.name,
                "page_number": None,
                "section": "Text document",
                "text": chunk
            })
    except Exception as e:
        print(f"Could not parse text file {path.name}: {e}")
    return chunks


def load_documents():
    all_chunks = []

    for path in RAW_DIR.iterdir():
        if path.name.startswith("."):
            continue

        suffix = path.suffix.lower()
        print(f"Processing {path.name}")

        if suffix == ".pdf":
            file_chunks = extract_pdf(path)
        elif suffix == ".docx":
            file_chunks = extract_docx(path)
        elif suffix in [".xlsx", ".xls"]:
            file_chunks = extract_xlsx(path)
        elif suffix in [".txt", ".md"]:
            file_chunks = extract_txt_md(path)
        else:
            print(f"Skipping unsupported file: {path.name}")
            continue

        for idx, chunk in enumerate(file_chunks):
            chunk["chunk_id"] = f"{path.stem}_{idx}"
            chunk["source_type"] = "approved_document"
            chunk["is_current"] = True

        all_chunks.extend(file_chunks)

    return all_chunks


def main():
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    VECTOR_DIR.mkdir(parents=True, exist_ok=True)

    chunks = load_documents()

    if not chunks:
        print("No chunks created. Put documents in data/raw first.")
        return

    texts = [c["text"] for c in chunks]

    vectorizer = TfidfVectorizer(stop_words="english")
    tfidf_matrix = vectorizer.fit_transform(texts)

    with open(CHUNKS_FILE, "w", encoding="utf-8") as f:
        json.dump(chunks, f, indent=2)

    with open(VECTORIZER_FILE, "wb") as f:
        pickle.dump(vectorizer, f)

    with open(MATRIX_FILE, "wb") as f:
        pickle.dump(tfidf_matrix, f)

    print(f"Created {len(chunks)} chunks")
    print(f"Saved chunks to {CHUNKS_FILE}")
    print(f"Saved vectorizer to {VECTORIZER_FILE}")
    print(f"Saved matrix to {MATRIX_FILE}")

    # Semantic embeddings for hybrid retrieval. Optional: if the embedding
    # library is not installed, the app falls back to TF-IDF-only search.
    build_embeddings(texts)


def build_embeddings(texts):
    try:
        from embeddings import DEFAULT_MODEL, embed_texts, embeddings_available
    except Exception as e:  # noqa: BLE001
        print(f"Skipping embeddings (import failed): {e}")
        return

    if not embeddings_available():
        print("Skipping embeddings: sentence-transformers not installed. "
              "Retrieval will use TF-IDF only.")
        return

    try:
        print(f"Encoding {len(texts)} chunks with {DEFAULT_MODEL} ...")
        matrix = embed_texts(texts)
        np.save(EMBEDDINGS_FILE, matrix)
        EMBEDDINGS_META_FILE.write_text(
            json.dumps({
                "model": DEFAULT_MODEL,
                "count": int(matrix.shape[0]),
                "dim": int(matrix.shape[1]),
            }, indent=2),
            encoding="utf-8",
        )
        print(f"Saved embeddings to {EMBEDDINGS_FILE} ({matrix.shape[0]}x{matrix.shape[1]})")
    except Exception as e:  # noqa: BLE001
        print(f"Skipping embeddings (encoding failed): {e}")


if __name__ == "__main__":
    main()
