import logging

import requests

logger = logging.getLogger(__name__)


class DifyClient:
    def __init__(self, base_url: str, api_key: str):
        self.base_url = base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    def list_datasets(self, page: int = 1, limit: int = 200) -> list[dict]:
        url = f"{self.base_url}/datasets?page={page}&limit={limit}"
        logger.debug(f"GET {url}")
        resp = requests.get(url, headers=self._headers)
        resp.raise_for_status()
        return resp.json().get("data", [])

    def list_datasets_to_csv(self, output_path: str, page: int = 1, limit: int = 200) -> None:
        import pandas as pd

        data = self.list_datasets(page=page, limit=limit)
        df = pd.DataFrame(data)[["id", "name"]]
        df.to_csv(output_path, index=False, encoding="utf-8-sig")
        logger.info(f"Saved {len(df)} datasets to {output_path}")

    def retrieve(
        self,
        dataset_id: str,
        query: str,
        top_k: int = 8,
        score_threshold: float = 0.0,
    ) -> list[str]:
        url = f"{self.base_url}/datasets/{dataset_id}/retrieve"
        payload = {
            "query": query,
            "retrieval_model": {
                "search_method": "semantic_search",
                "reranking_enable": False,
                "reranking_model": {
                    "reranking_provider_name": "",
                    "reranking_model_name": "",
                },
                "top_k": top_k,
                "score_threshold_enabled": score_threshold > 0,
                "score_threshold": score_threshold,
            },
        }
        logger.debug(f"Retrieving dataset={dataset_id} query={query[:60]!r}")
        resp = requests.post(url, headers=self._headers, json=payload)
        resp.raise_for_status()
        records = resp.json().get("records", [])
        contents = [r["segment"]["content"] for r in records]
        logger.debug(f"Retrieved {len(contents)} segments from dataset={dataset_id}")
        return contents
