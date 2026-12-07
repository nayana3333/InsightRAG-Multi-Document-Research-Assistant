"""Pre-downloads the ONNX models so the first request never waits on the network.

Run during the Docker build (see the root Dockerfile) or locally::

    python scripts/download_models.py [--reranker]

Models land in FASTEMBED_CACHE_PATH (or fastembed's default cache directory).
"""

from __future__ import annotations

import argparse
import os


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reranker", action="store_true", help="also download the cross-encoder reranker")
    args = parser.parse_args()

    from fastembed import TextEmbedding

    cache_dir = os.environ.get("FASTEMBED_CACHE_PATH") or None
    embedding_model = os.environ.get("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
    print(f"Downloading embedding model {embedding_model} ...")
    TextEmbedding(model_name=embedding_model, cache_dir=cache_dir)

    if args.reranker:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        reranker_model = os.environ.get("RERANKER_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")
        print(f"Downloading reranker {reranker_model} ...")
        TextCrossEncoder(model_name=reranker_model, cache_dir=cache_dir)

    print("Models ready.")


if __name__ == "__main__":
    main()
