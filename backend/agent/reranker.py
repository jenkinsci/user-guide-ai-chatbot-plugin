import math
from typing import List, Dict, Any
from manage_env import get_env
import requests
from langchain_core.documents import Document

RERANKER_PROVIDER = get_env("RERANKER_PROVIDER")
RERANKER_BASE_URL = get_env("RERANKER_BASE_URL")
RERANKER_MODEL_NAME = get_env("RERANKER_MODEL_NAME")
RERANKER_API_KEY = get_env("RERANKER_API_KEY")
REQUEST_TIMEOUT_SECONDS = 30
DICT_PROVIDERS = ("infinity", "cohere", "jina", "voyage")


def _is_valid_index(doc_index: Any, doc_count: int) -> bool:
    return (
        isinstance(doc_index, int)
        and not isinstance(doc_index, bool)
        and 0 <= doc_index < doc_count
    )


def _normalize_score(raw_score: Any) -> float:
    if (
        isinstance(raw_score, bool)
        or not isinstance(raw_score, (int, float))
        or not math.isfinite(raw_score)
    ):
        return 0.0
    return float(raw_score)


def get_reranked_documents(
    search_query: str,
    documents_list: List[Document],
) -> List[Dict[str, Any]]:
    """
    Reranks a list of documents using an agnostic provider approach.
    Returns a sorted list of dictionaries with 'index', 'score', and 'document'.
    """
    if RERANKER_PROVIDER not in DICT_PROVIDERS and RERANKER_PROVIDER != "tei":
        raise ValueError(f"Unsupported provider format: {RERANKER_PROVIDER}")

    if not documents_list:
        return []

    request_headers: Dict[str, str] = {"Content-Type": "application/json"}
    if RERANKER_API_KEY:
        request_headers["Authorization"] = f"Bearer {RERANKER_API_KEY}"

    texts = [d.page_content for d in documents_list]

    if RERANKER_PROVIDER in DICT_PROVIDERS:
        request_payload: Dict[str, Any] = {
            "model": RERANKER_MODEL_NAME,
            "query": search_query,
            "documents": texts,
            "return_documents": False,
        }
    else:
        request_payload = {"query": search_query, "texts": texts}

    try:
        api_response = requests.post(
            url=f"{RERANKER_BASE_URL.rstrip('/')}/rerank",
            headers=request_headers,
            json=request_payload,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        api_response.raise_for_status()
        parsed_response = api_response.json()
    except requests.exceptions.RequestException as error:
        raise Exception(f"API request failed: {error}")

    standardized_results: List[Dict[str, Any]] = []

    if RERANKER_PROVIDER in DICT_PROVIDERS:
        if not isinstance(parsed_response, dict):
            return []
        results_key = "data" if RERANKER_PROVIDER == "voyage" else "results"
        raw_results = parsed_response.get(results_key, [])
        if not isinstance(raw_results, list):
            return []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            doc_index = item.get("index")
            doc_score = _normalize_score(item.get("relevance_score", 0.0))

            if _is_valid_index(doc_index, len(documents_list)):
                standardized_results.append(
                    {
                        "index": doc_index,
                        "score": doc_score,
                        "document": documents_list[doc_index],
                    }
                )

    elif RERANKER_PROVIDER == "tei":
        if not isinstance(parsed_response, list):
            return []
        for item in parsed_response:
            if not isinstance(item, dict):
                continue
            doc_index = item.get("index")
            doc_score = _normalize_score(item.get("score", 0.0))

            if _is_valid_index(doc_index, len(documents_list)):
                standardized_results.append(
                    {
                        "index": doc_index,
                        "score": doc_score,
                        "document": documents_list[doc_index],
                    }
                )

    standardized_results.sort(key=lambda x: x["score"], reverse=True)

    return standardized_results
