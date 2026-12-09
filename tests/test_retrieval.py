import numpy as np

from app.retrieval import HybridRetriever


def test_lexical_retrieval_prefers_matching_security_text():
    chunks = [
        {"filename": "network.md", "section": None, "content": "Firewall segmentation and egress filtering"},
        {"filename": "identity.md", "section": None, "content": "Detect password spraying through failed authentication events"},
    ]
    scores = HybridRetriever._lexical_scores("password spraying detection", chunks)
    assert isinstance(scores, np.ndarray)
    assert scores[1] > scores[0]
