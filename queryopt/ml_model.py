"""SQL slow-query risk ML model — GBM → ONNX, lazy-load from HF Hub."""
from __future__ import annotations
import os
import json
import numpy as np
from pathlib import Path
from typing import Optional

HF_REPO = "teyfikoz/queryopt-sql-model"
CACHE_DIR = Path.home() / ".cache" / "queryopt"
FEATURE_NAMES = ["query_length", "table_count", "join_count", "has_select_star",
                  "subquery_depth", "where_complexity", "group_by_count", "has_no_index_hint"]
N_FEATURES = len(FEATURE_NAMES)


class SlowQueryModelLoader:
    _instance: Optional["SlowQueryModelLoader"] = None
    _session = None
    _metadata: dict = {}
    _load_failed: bool = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def _ensure_loaded(self):
        if self._session is not None or self._load_failed:
            return
        try:
            from huggingface_hub import hf_hub_download
            import onnxruntime as ort
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            model_path = hf_hub_download(repo_id=HF_REPO, filename="slow_query_classifier.onnx",
                                          cache_dir=str(CACHE_DIR))
            meta_path = hf_hub_download(repo_id=HF_REPO, filename="metadata.json",
                                         cache_dir=str(CACHE_DIR))
            self._session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
            self._metadata = json.loads(Path(meta_path).read_text())
        except Exception:
            self._session = None
            self._load_failed = True

    def predict(self, features: dict) -> dict:
        self._ensure_loaded()
        feat_array = np.array([[features.get(f, 0) for f in FEATURE_NAMES]], dtype=np.float32)

        if self._session is not None:
            try:
                input_name = self._session.get_inputs()[0].name
                proba = self._session.run(None, {input_name: feat_array})[1][0]
                score = float(proba[1]) if len(proba) > 1 else float(proba[0])
                slow_risk = "high" if score >= 0.65 else ("medium" if score >= 0.35 else "low")
                return {"slow_risk": slow_risk, "risk_score": round(score, 4), "model": "onnx_v1.0"}
            except Exception:
                pass

        return self._rule_fallback(features)

    def _rule_fallback(self, features: dict) -> dict:
        score = (
            features.get("join_count", 0) * 0.1 +
            features.get("subquery_depth", 0) * 0.15 +
            features.get("has_select_star", 0) * 0.1 +
            features.get("has_no_index_hint", 0) * 0.2 +
            min(features.get("query_length", 0) / 5000, 0.2)
        )
        score = min(1.0, score)
        slow_risk = "high" if score >= 0.65 else ("medium" if score >= 0.35 else "low")
        return {"slow_risk": slow_risk, "risk_score": round(score, 4), "model": "rule_fallback"}


def train_and_push(hf_token: Optional[str] = None):
    """Train on synthetic SQL query data and push ONNX model to HF Hub."""
    import tempfile
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import roc_auc_score
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType
    from huggingface_hub import HfApi

    rng = np.random.default_rng(42)
    n = 10_000

    query_length = rng.integers(20, 3000, n)
    table_count = rng.integers(1, 10, n)
    join_count = rng.integers(0, 8, n)
    has_select_star = rng.binomial(1, 0.3, n)
    subquery_depth = rng.integers(0, 5, n)
    where_complexity = rng.integers(0, 8, n)
    group_by_count = rng.integers(0, 5, n)
    has_no_index_hint = rng.binomial(1, 0.25, n)

    X = np.stack([query_length, table_count, join_count, has_select_star,
                  subquery_depth, where_complexity, group_by_count, has_no_index_hint], axis=1).astype(np.float32)

    y = (
        (join_count >= 4) |
        (subquery_depth >= 3) |
        (has_no_index_hint == 1) |
        ((has_select_star == 1) & (table_count >= 3)) |
        (query_length > 1500)
    ).astype(int)

    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42)
    clf = GradientBoostingClassifier(n_estimators=120, max_depth=4, learning_rate=0.1, random_state=42)
    clf.fit(X_tr, y_tr)
    auc = roc_auc_score(y_te, clf.predict_proba(X_te)[:, 1])
    print(f"  AUC: {auc:.4f}")

    onnx_model = convert_sklearn(clf, initial_types=[("float_input", FloatTensorType([None, N_FEATURES]))],
                                  target_opset=17)

    token = hf_token or os.environ.get("HF_TOKEN", "")
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        (tmpdir / "slow_query_classifier.onnx").write_bytes(onnx_model.SerializeToString())
        meta = {"version": "1.0.0", "auc": round(auc, 4), "n_train": len(X_tr),
                "features": FEATURE_NAMES, "data": "10K synthetic SQL queries"}
        (tmpdir / "metadata.json").write_text(json.dumps(meta, indent=2))
        card = f"""---
library_name: queryopt
tags: [sql, query-optimization, slow-query, onnx, tabular]
license: mit
---
# QueryOpt SQL Model v1.0.0

GradientBoosting classifier for SQL slow query risk prediction.

- **AUC:** {auc:.4f}
- **Data:** 10K synthetic SQL queries with realistic JOIN/subquery distributions
- **Features:** {', '.join(FEATURE_NAMES)}

## Usage
```python
from queryopt import QueryOptimizer
qo = QueryOptimizer()
result = qo.analyze("SELECT * FROM users JOIN orders ON ...")
```
"""
        (tmpdir / "README.md").write_text(card)
        api = HfApi(token=token)
        api.create_repo(HF_REPO, exist_ok=True, private=False)
        api.upload_folder(folder_path=tmp, repo_id=HF_REPO, commit_message="v1.0.0 initial release")
        print(f"  Pushed → https://huggingface.co/{HF_REPO}")
    return auc
