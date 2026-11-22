"""Offline, non-neural TF-IDF/LSA study. Not an embedding service or memory path.

Requires already installed numpy/sklearn only. It does not install anything,
download weights, import nianqing, call a network, or read user databases.
Synthetic bilingual bridge texts are deliberately disclosed in corpus.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import sklearn
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits

try:
    import resource
except ImportError:  # Research can run on Windows; no memory measurement claim there.
    resource = None


def measure(queries, retrieve):
    rows, latencies = [], []
    for case in queries:
        start = time.perf_counter()
        found = retrieve(case["query"])
        latencies.append((time.perf_counter() - start) * 1000)
        expected = set(case["relevant"])
        ranks = [i for i, key in enumerate(found, 1) if key in expected]
        rows.append(
            {
                "id": case["id"],
                "kind": case["kind"],
                "expected": sorted(expected),
                "retrieved": found,
                "recall_at_5": len(expected.intersection(found[:5])) / len(expected)
                if expected
                else None,
                "recall_at_10": len(expected.intersection(found[:10])) / len(expected)
                if expected
                else None,
                "precision_at_5": len(expected.intersection(found[:5])) / 5,
                "precision_at_10": len(expected.intersection(found[:10])) / 10,
                "mrr": 1 / ranks[0] if ranks else 0,
                "ndcg_at_10": 1 / np.log2(ranks[0] + 1) if ranks and ranks[0] <= 10 else 0,
                "empty_correct": not found if not expected else None,
            }
        )
    positive = [r for r in rows if r["expected"]]
    negative = [r for r in rows if not r["expected"]]

    def avg(key):
        return statistics.mean(r[key] for r in positive)

    returned = sum(len(r["retrieved"]) for r in rows)
    relevant_returned = sum(len(set(r["retrieved"]).intersection(r["expected"])) for r in rows)
    return {
        "recall_at_5": avg("recall_at_5"),
        "recall_at_10": avg("recall_at_10"),
        "precision_at_5": avg("precision_at_5"),
        "precision_at_10": avg("precision_at_10"),
        "mrr": avg("mrr"),
        "ndcg_at_10": avg("ndcg_at_10"),
        "empty_correct_rate": statistics.mean(r["empty_correct"] for r in negative),
        "empty_false_positive_queries": sum(not r["empty_correct"] for r in negative),
        "returned_candidates": returned,
        "relevant_returned_candidates": relevant_returned,
        "irrelevant_candidate_fraction": (returned - relevant_returned) / returned
        if returned
        else 0,
        "latency_ms_p50": float(np.percentile(latencies, 50)),
        "latency_ms_p95": float(np.percentile(latencies, 95)),
        "queries": rows,
    }


def experiment():
    here = Path(__file__).resolve().parent
    raw = (here / "corpus.json").read_bytes()
    corpus = json.loads(raw)
    ids = [d["id"] for d in corpus["documents"]]
    docs = [d["text"] for d in corpus["documents"]]
    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), sublinear_tf=True)
    fit_start = time.perf_counter()
    vectorizer.fit(corpus["unlabeled_training"] + docs)
    sparse_docs = vectorizer.transform(docs)
    train = vectorizer.transform(corpus["unlabeled_training"] + docs)

    def retriever(kind, threshold, svd=None):
        indexed = sparse_docs if kind == "tfidf" else normalize(svd.transform(sparse_docs))

        def get(query):
            vector = vectorizer.transform([query])
            if kind == "tfidf":
                scores = (indexed @ vector.T).toarray().reshape(-1)
            else:
                scores = (indexed @ normalize(svd.transform(vector)).T).reshape(-1)
            order = np.argsort(-scores, kind="stable")
            return [ids[i] for i in order[:10] if scores[i] >= threshold]

        return get

    thresholds = [0.05, 0.1, 0.2, 0.3, 0.4, 0.5]
    candidates = []
    for threshold in thresholds:
        result = measure(corpus["development"], retriever("tfidf", threshold))
        candidates.append((result["mrr"] + result["empty_correct_rate"], threshold, result))
    _, threshold, dev = max(candidates, key=lambda x: (x[0], x[1]))
    lexical = measure(corpus["heldout"], retriever("tfidf", threshold))
    lexical["selected_threshold"] = threshold
    lexical["development_mrr"] = dev["mrr"]

    candidates = []
    for components in [4, 8, 12]:
        svd = TruncatedSVD(n_components=components, random_state=7).fit(train)
        for threshold in thresholds:
            result = measure(corpus["development"], retriever("lsa", threshold, svd))
            candidates.append(
                (
                    result["mrr"] + result["empty_correct_rate"],
                    -components,
                    threshold,
                    svd,
                    result,
                )
            )
    _, negative_components, threshold, svd, dev = max(candidates, key=lambda x: (x[0], x[1], x[2]))
    latent = measure(corpus["heldout"], retriever("lsa", threshold, svd))
    latent["selected_components"] = -negative_components
    latent["selected_threshold"] = threshold
    latent["development_mrr"] = dev["mrr"]

    return {
        "study": "isolated non-neural character TF-IDF versus truncated-SVD LSA",
        "experiment_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "corpus_sha256": hashlib.sha256(raw).hexdigest(),
        "environment": {
            "python": sys.version.split()[0],
            "numpy": np.__version__,
            "sklearn": sklearn.__version__,
            "numeric_thread_limit": 1,
            "dependency_install_performed": False,
        },
        "documents": len(docs),
        "unlabeled_training_documents": len(corpus["unlabeled_training"]),
        "development_queries": len(corpus["development"]),
        "heldout_queries": len(corpus["heldout"]),
        "parameter_selection": "development MRR + empty accuracy; ties prefer fewer components then higher threshold; heldout labels not used in fit/selection",
        "training_disclosure": "Synthetic unlabelled corpus explicitly includes bilingual topic bridges and evaluation vocabulary. Only queries/labels are held out, not the topic concepts. This is an illustrative corpus-specific result, not pretrained neural inference, natural-language generalization or independent human annotation.",
        "metric_definition": "Recall/MRR/nDCG and fixed-denominator Precision@k average over 18 nonempty heldout queries; empty accuracy over four empty queries. Each positive has one relevant item, so max Precision@5=0.2, Precision@10=0.1. Irrelevant fraction covers all returned items including empty queries.",
        "lexical_tfidf": lexical,
        "lsa": latent,
        "total_fit_and_measure_seconds": time.perf_counter() - fit_start,
        "process_peak_rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if resource and sys.platform.startswith("linux")
        else None,
        "neural_embedding_tested": False,
        "real_model_weights_loaded": False,
        "cpu_neural_inference_tested": False,
        "windows_execution_tested": False,
        "business_memory_store_used": False,
        "privacy_permission_validation_tested": False,
        "model_vector_storage_estimates_bytes_float32": {
            str(n): {str(dim): n * dim * 4 for dim in (384, 512, 768)}
            for n in (1000, 10000, 100000)
        },
        "storage_estimate_scope": "Vectors only; excludes model, index, metadata, duplicate revisions, process and DB overhead. Not a measured neural memory footprint.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        report = experiment()
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(output)
    else:
        print(output, end="")


if __name__ == "__main__":
    main()
