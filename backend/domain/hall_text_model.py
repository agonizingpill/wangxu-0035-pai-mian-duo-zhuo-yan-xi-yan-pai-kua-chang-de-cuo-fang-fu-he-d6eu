"""Estimate hall labels from historical announcement text using Complement Naive Bayes.

Only distinct same-text originals may train the model.  Late supplementary records
can contain many photocopies of one batch; copies are kept for separate checkback
but must never weight the candidate scores, and retries must not duplicate them.
"""
from collections import Counter
from hashlib import sha256
import json

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import ComplementNB

from core.errors import DomainError


def original_training_rows(rows):
    """Drop photocopies and collapse repeated same-text originals.

    Rows without a ``record_kind`` marker are treated as originals so direct
    callers and legacy fixtures keep working.  Exact ``(hall, dispatch_text)``
    duplicates are one effective sample: printing a text thirty-seven times
    is still one piece of evidence.
    """
    seen = set()
    effective = []
    copy_markers = {"copy", "photocopy", "photocopied", "复印件"}
    for row in rows:
        kind = row.get("record_kind", row.get("kind", "original"))
        if str(kind).lower() in copy_markers:
            continue
        identity = (row["hall"], row["dispatch_text"])
        if identity in seen:
            continue
        seen.add(identity)
        effective.append(row)
    return effective


def classify(rows, text):
    rows = original_training_rows(rows)
    counts = Counter(row["hall"] for row in rows)
    if len(counts) < 2 or min(counts.values()) < 3:
        raise DomainError(409, "Hall screening requires at least three sample announcements per hall")
    model = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), sublinear_tf=True)
    features = model.fit_transform([row["dispatch_text"] for row in rows])
    query = model.transform([text])
    estimator = ComplementNB(alpha=0.65).fit(features, [row["hall"] for row in rows])
    probabilities = estimator.predict_proba(query)[0]
    ranking = sorted(
        [{"hall": str(label), "score": round(float(p), 6)} for label, p in zip(estimator.classes_, probabilities, strict=True)],
        key=lambda item: (-item["score"], item["hall"]),
    )
    return {"method": "complement_naive_bayes", "candidate_halls": ranking,
            "top_suggestion": ranking[0]["hall"] if query.nnz and ranking[0]["score"] >= .58 else None,
            "training_sha256": sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
            "training_sample_count": len(rows)}
