"""
RAGAS evaluation for retrieval quality.

Usage (inside the pipeline container — requires requirements-eval.txt):

  python eval/evaluate.py --qa eval/qa_pairs.json

The QA pairs file is a JSON list:
  [
    {"question": "What is the onboarding process?", "ground_truth": "..."},
    ...
  ]

Metrics reported:
  context_precision  — are retrieved chunks relevant to the question?
  context_recall     — does the retrieved context cover the ground truth?
"""
import argparse
import json
import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)


def run_eval(qa_pairs: list[dict], k: int = 5) -> dict:
    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import context_precision, context_recall
    except ImportError:
        log.error(
            "RAGAS not installed. Run: pip install -r requirements-eval.txt"
        )
        sys.exit(1)

    from retrieval.retriever import retrieve

    data: dict[str, list] = {
        "question": [],
        "contexts": [],
        "ground_truth": [],
    }

    for pair in qa_pairs:
        question = pair["question"]
        results = retrieve(question, k=k)
        data["question"].append(question)
        data["contexts"].append([r["text"] for r in results])
        data["ground_truth"].append(pair["ground_truth"])

    dataset = Dataset.from_dict(data)
    scores = evaluate(dataset, metrics=[context_precision, context_recall])
    return scores


def main():
    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser(description="Evaluate retrieval quality with RAGAS")
    parser.add_argument("--qa", required=True, help="Path to JSON file with QA pairs")
    parser.add_argument("--k", type=int, default=5, help="Chunks to retrieve per question")
    args = parser.parse_args()

    qa_path = Path(args.qa)
    if not qa_path.exists():
        log.error("QA file not found: %s", qa_path)
        sys.exit(1)

    qa_pairs = json.loads(qa_path.read_text())
    log.info("Loaded %d QA pairs from %s", len(qa_pairs), qa_path)

    from storage.vector_store import wait_for_qdrant
    wait_for_qdrant()

    scores = run_eval(qa_pairs, k=args.k)
    print("\n=== RAGAS Evaluation Results ===")
    print(scores)
    return scores


if __name__ == "__main__":
    main()
