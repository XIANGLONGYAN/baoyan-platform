"""Offline metrics for independently labeled requests; unjudged supply is not empty supply."""
import argparse
import json
import math
from pathlib import Path


def mean(values):
    return sum(values) / len(values) if values else None


def evaluate(cases, k=5):
    if not isinstance(k, int) or not 1 <= k <= 10:
        raise ValueError('K must be between 1 and 10')
    precision, recall, ndcg, fulfilled = [], [], [], []
    sufficient = sufficient_success = audited = unjudged = false_empty = correct_empty = 0
    for case in cases:
        if case.get('relevant') is None:
            unjudged += 1
            continue
        if case.get('dataset_version') is None:
            raise ValueError('Labeled cases require a fixed dataset version')
        ratings = case['relevant']
        if any(not isinstance(v, (int, float)) or v < 0 or not math.isfinite(v) for v in ratings.values()):
            raise ValueError('Invalid relevance grade')
        returned = case['returned'][:k]
        if len(returned) != len(set(returned)):
            raise ValueError('Duplicate result identity')
        audited += 1
        relevant = {mid for mid, grade in ratings.items() if grade > 0}
        valid = set(returned) & relevant
        precision.append(len(valid) / k)
        if relevant:
            recall.append(len(valid) / len(relevant))
            fulfilled.append(len(valid) / min(k, len(relevant)))
            ideal = sum((2**grade - 1) / math.log2(i+2) for i, grade in enumerate(sorted(ratings.values(), reverse=True)[:k]))
            dcg = sum((2**ratings.get(mid, 0)-1) / math.log2(i+2) for i, mid in enumerate(returned))
            ndcg.append(dcg / ideal)
            if not returned:
                false_empty += 1
        elif not returned:
            correct_empty += 1
        if len(relevant) >= k:
            sufficient += 1
            sufficient_success += len(valid) == k
    return {'k': k, 'audited_requests': audited, 'unjudged_requests': unjudged,
            'precision_at_k': mean(precision), 'recall_at_k': mean(recall), 'ndcg_at_k': mean(ndcg),
            'supply_sufficient_rate': sufficient / audited if audited else None,
            'sufficient_supply_coverage': sufficient_success / sufficient if sufficient else None,
            'available_candidate_fulfillment': mean(fulfilled), 'false_empty': false_empty, 'correct_empty': correct_empty,
            'note': 'Only measures the supplied independently labeled set, not national or real admissions coverage.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('labels', type=Path)
    parser.add_argument('--k', type=int, default=5)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(json.loads(args.labels.read_text(encoding='utf-8')), args.k)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
