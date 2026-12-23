import json
from pathlib import Path

import numpy as np

from app.evidence import extract, route
from app.text import BM25, tokenize
from codeir.indexing import DenseEncoder, IndexManager
from codeir.search import _file_ranking, search
from scripts.s23.code_index import FunctionRecord
from scripts.s23.hybrid import (
    HybridWeights, bm25_ranking, graph_ranking, hybrid_rank, is_test_record,
    path_ranking, symbol_ranking, test_ranking, test_usage_ranking,
)

ROOT = Path("/mnt/f/IR/IR")
PID = "abbcdfeba7af842f"
IID = "abbcdfeba7af842f-commit-33317b4846f1ac85"
idx = IndexManager(data_dir=Path("/home/three/.codeir/indexes")).load(PID, IID)
task = json.loads((ROOT / "reports/final_presentation/artifacts/orderflow_task.json").read_text(encoding="utf-8"))
q4 = task["request"]["issue"]
queries = {
    "Q1": "OrderService.cancel raises InvalidTransition.",
    "Q2": "Inventory is incorrectly restored after cancellation.",
    "Q3": "Which functions call release_reservation?",
    "Q4": q4,
}
allowed = set(FunctionRecord.__dataclass_fields__)
records = [FunctionRecord(**{k: row.get(k) for k in allowed}) for row in idx.functions]
impl = [r for r in records if not is_test_record(r)]
tests = [r for r in records if is_test_record(r)]
record_map = {r.function_id: r for r in records}
dense_model = (idx.manifest.get("dense") or {}).get("model")
model = DenseEncoder.get(dense_model)
lookup = {fid: i for i, fid in enumerate(idx.dense_functions)}


def topn(rows, n=10):
    return [
        {"rank": i, "id": key, "path": (record_map[key].path if key in record_map else key),
         "function": (record_map[key].qualified_name if key in record_map else None),
         "score": round(float(score), 10)}
        for i, (key, score) in enumerate(rows[:n], 1)
    ]


def query_encode(q):
    return model.encode(
        ["Represent this query for searching relevant code: " + q],
        normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False,
    )[0].astype(np.float32)


out = {
    "status": "reproduction_using_frozen_source_and_existing_index",
    "index_id": IID, "commit": idx.revision["commit"],
    "n_files": len(idx.files), "n_functions": len(idx.functions),
    "model": dense_model, "queries": {},
}
qvecs = {}
for qid, q in queries.items():
    ev = extract(q)
    routing = route(ev, dense_available=bool(idx.dense_functions))
    qvec = query_encode(q)
    qvecs[qid] = qvec
    dense_raw = {
        fid: float(np.asarray(idx.dense_function_vectors[lookup[fid]], dtype=np.float32) @ qvec)
        for fid in idx.function_map if fid in lookup
    }
    dense_rank = sorted(
        ((k, v) for k, v in dense_raw.items() if k in record_map and not is_test_record(record_map[k])),
        key=lambda x: (-x[1], x[0]),
    )
    bm25 = bm25_ranking(q, impl)
    symbol = symbol_ranking(q, impl)
    path = path_ranking(q, impl)
    path_lookup = dict(path)
    # The source builds path_function_scores in eligible-record order, not by
    # sorting the expanded functions by the file path score.
    path_funcs = [(r.function_id, path_lookup[r.path]) for r in impl if r.path in path_lookup]
    public_tests = test_ranking(q, tests)[:3]
    test_usage = test_usage_ranking(public_tests, impl, tests)
    graph = graph_ranking([x for x, _ in bm25[:10] + symbol[:10]], impl, hops=1)
    weights = HybridWeights(
        bm25=0.60 * routing.w_bm25, dense=0.50 * routing.w_dense,
        symbol=0.20, path=0.10, graph=0.10, test=0.02, rerank=0.05, graph_hops=1,
    )
    coarse_files, _ = _file_ranking(idx, q, routing, bool(idx.dense_files), dense_model)
    fn_records, _ = hybrid_rank(
        q, records, dense_scores=dense_raw, weights=weights, coarse_file_ranking=coarse_files,
    )
    direct = search(idx, q, method="D+", top_k=10)
    coarse_rank = {p: i for i, (p, _s) in enumerate(coarse_files, 1)}
    final = []
    for rank, rec in enumerate(fn_records[:10], 1):
        ranks = {}
        for name, ranking in (
            ("bm25", bm25), ("dense", dense_rank), ("symbol", symbol),
            ("graph", graph), ("test", test_usage),
        ):
            ranks[name] = next((i for i, (k, _s) in enumerate(ranking, 1) if k == rec.function_id), None)
        ranks["path"] = next((i for i, (k, _s) in enumerate(path_funcs, 1) if k == rec.function_id), None)
        wmap = {"bm25": weights.bm25, "dense": weights.dense, "symbol": weights.symbol,
                "path": weights.path, "graph": weights.graph, "test": weights.test}
        contributions = {
            name: (wmap[name] / (weights.rrf_k + rnk)) if rnk else 0.0
            for name, rnk in ranks.items()
        }
        base = sum(contributions.values())
        # Current source tests function_id against rank_maps["path"], which is keyed by path.
        agreement = sum(ranks.get(name) is not None for name in ("bm25", "dense", "symbol", "graph", "test"))
        rerank_factor = 1.0 + weights.rerank * agreement / 6.0
        coarse_factor = 1.0 + 0.15 / (weights.rrf_k + coarse_rank.get(rec.path, len(coarse_rank) + 1))
        computed = base * rerank_factor * coarse_factor
        final.append({
            "rank": rank, "function_id": rec.function_id, "path": rec.path,
            "function": rec.qualified_name, "lines": [rec.start_line, rec.end_line],
            "raw_scores": rec.signals, "ranks": ranks,
            "rrf_contributions": {k: round(v, 12) for k, v in contributions.items()},
            "base_rrf": round(base, 12), "agreement_count_current_source": agreement,
            "rerank_factor": round(rerank_factor, 10),
            "coarse_file_rank": coarse_rank.get(rec.path), "coarse_factor": round(coarse_factor, 10),
            "computed_final": round(computed, 10), "reported_final": rec.final_score,
            "difference": round(rec.final_score - computed, 10), "relations": rec.relations,
        })
    out["queries"][qid] = {
        "query": q, "features": ev.to_dict(), "routing": routing.to_dict(),
        "weights": weights.to_dict(),
        "file_top10": [
            {"rank": r["rank"], "path": r["path"], "score": r["score"],
             "bm25_rank": r.get("bm25_rank"), "dense_rank": r.get("dense_rank")}
            for r in direct["files"]
        ],
        "signal_top10": {
            "bm25": topn(bm25), "dense": topn(dense_rank), "symbol": topn(symbol),
            "path": topn(path_funcs), "graph": topn(graph), "test": topn(test_usage),
        },
        "final_top10": final,
        "program_vs_manual_max_abs_error": max(abs(x["difference"]) for x in final),
        "search_matches_hybrid_rank": [x["function_id"] for x in final] == [x["function_id"] for x in direct["functions"]],
    }
    if qid == "Q4":
        seed_pairs = bm25[:10] + symbol[:10]
        seed_ids = list(dict.fromkeys(k for k, _s in seed_pairs))
        graph_rank_map = {k: i for i, (k, _s) in enumerate(graph, 1)}
        graph_score_map = dict(graph)
        target_names = {
            "OrderService.cancel", "InventoryService.release_reservation",
            "StockLedger.release", "ShippingService.outstanding_quantities",
        }
        targets = {}
        for r in records:
            if r.qualified_name not in target_names:
                continue
            outgoing = []
            if r.function_id in idx.graph:
                for _src, dst, attrs in idx.graph.out_edges(r.function_id, data=True):
                    if attrs.get("type") == "invokes" and dst in record_map:
                        outgoing.append(record_map[dst].qualified_name)
            incoming = []
            if r.function_id in idx.graph:
                for src, _dst, attrs in idx.graph.in_edges(r.function_id, data=True):
                    if attrs.get("type") == "invokes" and src in record_map:
                        incoming.append(record_map[src].qualified_name)
            targets[r.qualified_name] = {
                "function_id": r.function_id, "is_seed": r.function_id in seed_ids,
                "graph_rank": graph_rank_map.get(r.function_id),
                "graph_score": round(float(graph_score_map.get(r.function_id, 0.0)), 10),
                "ast_call_names": r.calls,
                "invokes_edges_to": sorted(set(outgoing)),
                "invokes_edges_from": sorted(set(incoming)),
            }
        out["graph_analysis_q4"] = {
            "seed_count": len(seed_ids),
            "seeds": [{"function_id": k, "path": record_map[k].path,
                        "function": record_map[k].qualified_name} for k in seed_ids],
            "targets": targets,
            "graph_hops": 1,
            "score_rules": {"caller": "0.75/(level+1)", "callee": "1.0/(level+1)",
                            "same_file": "0.25/(level+1)"},
        }

rec = next(r for r in records if r.qualified_name == "InventoryService.release_reservation")
code_text = "\n".join((rec.path, rec.qualified_name, rec.signature, rec.docstring, rec.code[:12000]))
code_vec = model.encode([code_text], normalize_embeddings=True, convert_to_numpy=True,
                        show_progress_bar=False)[0].astype(np.float32)
stored = idx.dense_function_vectors[lookup[rec.function_id]].astype(np.float32)
tok = model.tokenizer
raw_ids = tok.encode(code_text, add_special_tokens=True, truncation=False)
trunc_ids = tok.encode(code_text, add_special_tokens=True, truncation=True, max_length=model.max_seq_length)
q4vec = qvecs["Q4"]
out["encoder_example"] = {
    "function_id": rec.function_id, "path": rec.path, "qualified_name": rec.qualified_name,
    "lines": [rec.start_line, rec.end_line], "exact_input_string": code_text,
    "input_chars": len(code_text), "tokenizer_class": type(tok).__name__,
    "tokenizer_name_or_path": getattr(tok, "name_or_path", None),
    "token_strings": tok.convert_ids_to_tokens(raw_ids),
    "raw_token_count_with_special_tokens": len(raw_ids),
    "effective_token_count_at_max_seq_length": len(trunc_ids),
    "model_max_seq_length_setting": int(model.max_seq_length),
    "runtime_device": str(model.device),
    "backbone_parameter_count": int(sum(p.numel() for p in model[0].auto_model.parameters())),
    "backbone_parameter_dtype": str(next(model[0].auto_model.parameters()).dtype),
    "vector_dimension": int(code_vec.shape[0]), "vector_dtype": str(code_vec.dtype),
    "vector_first10": [round(float(x), 8) for x in code_vec[:10]],
    "vector_l2_norm": round(float(np.linalg.norm(code_vec)), 10),
    "stored_vector_max_abs_difference": round(float(np.max(np.abs(code_vec - stored))), 10),
    "stored_vector_first10": [round(float(x), 8) for x in stored[:10]],
    "query_prefix": "Represent this query for searching relevant code: ",
    "q4_query_vector_first10": [round(float(x), 8) for x in q4vec[:10]],
    "q4_query_vector_l2_norm": round(float(np.linalg.norm(q4vec)), 10),
    "q4_cosine_with_code": round(float(q4vec @ code_vec), 10),
    "all_query_cosines_with_code": {k: round(float(v @ code_vec), 10) for k, v in qvecs.items()},
}

doc_index = next(i for i, row in enumerate(impl) if row.function_id == rec.function_id)
doc_texts = [
    "\n".join((row.path, row.qualified_name, row.signature, row.docstring, row.code))
    for row in impl
]
bm = BM25([tokenize(text) for text in doc_texts])
unique_terms = sorted(set(tokenize(q4)))
term_rows = []
for term in unique_terms:
    posting = dict(bm.postings.get(term, []))
    tf = int(posting.get(doc_index, 0))
    if not tf:
        continue
    df = len(posting)
    idf = float(np.log(1.0 + (bm.n_docs - df + 0.5) / (df + 0.5)))
    dl = bm.doc_len[doc_index]
    norm = tf + bm.k1 * (1 - bm.b + bm.b * dl / bm.avg_len)
    contrib = idf * tf * (bm.k1 + 1.0) / norm
    term_rows.append({
        "term": term, "tf": tf, "df": df, "idf": round(idf, 10),
        "length_norm_denominator": round(norm, 10), "contribution": round(contrib, 10),
    })
out["bm25_example"] = {
    "query": q4, "query_tokens": tokenize(q4), "unique_query_terms": unique_terms,
    "n_documents": bm.n_docs, "loaded_index_bm25_n_documents_including_tests": idx.function_bm25.n_docs,
    "document_length": bm.doc_len[doc_index],
    "average_document_length": round(float(bm.avg_len), 10),
    "k1": bm.k1, "b": bm.b, "matching_terms": term_rows,
    "sum_contributions": round(sum(row["contribution"] for row in term_rows), 10),
    "program_bm25_raw": round(float(bm.scores(tokenize(q4)).get(doc_index, 0.0)), 10),
}
target = ROOT / "reports/final_presentation/artifacts/orderflow_four_queries.json"
target.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({
    "target": str(target),
    "routes": {k: v["routing"]["rule"] for k, v in out["queries"].items()},
    "top1": {k: (v["final_top10"][0]["function"], v["final_top10"][0]["reported_final"])
             for k, v in out["queries"].items()},
    "max_manual_error": max(v["program_vs_manual_max_abs_error"] for v in out["queries"].values()),
    "encoder_tokens": out["encoder_example"]["raw_token_count_with_special_tokens"],
    "encoder_dim": out["encoder_example"]["vector_dimension"],
    "cosine_q4": out["encoder_example"]["q4_cosine_with_code"],
}, ensure_ascii=False, indent=2))
