"""Late announcement supplements: original records versus photocopies.

The review model trains only on distinct same-text originals.  Photocopies are
durable records too, but they exist for separate original/copy checkback and
never change candidate scores.  Batch intake is idempotent: replaying the same
batch reference and copy indices inserts nothing and leaves every count stable.
"""
from core.errors import DomainError

ORIGINAL = "original"
COPY = "copy"

# The historical review window keeps at most this many announcement rows in
# mind; originals are far fewer, while copy checkback pages within the same
# bound.
REVIEW_WINDOW = 300


def training_rows(conn, event):
    """Distinct original announcements used as model evidence for one banquet."""
    return conn.execute(
        """
        SELECT a.reference, a.hall, a.dispatch_text
        FROM announcement_examples a
        JOIN dining_halls h ON h.code = a.hall
        WHERE h.event = %s AND a.record_kind = %s
        ORDER BY a.hall, a.reference
        """,
        (event, ORIGINAL),
    ).fetchall()


def record_counts(conn, event):
    rows = conn.execute(
        """
        SELECT a.record_kind AS kind, count(*) AS total
        FROM announcement_examples a
        JOIN dining_halls h ON h.code = a.hall
        WHERE h.event = %s
        GROUP BY a.record_kind
        """,
        (event,),
    ).fetchall()
    counts = {row["kind"]: row["total"] for row in rows}
    original_records = counts.get(ORIGINAL, 0)
    copies = counts.get(COPY, 0)
    # Effective originals are distinct same-text announcements; a re-issued or
    # duplicated text is one training sample just like a photocopy is not a new
    # piece of evidence.
    valid_originals = conn.execute(
        """
        SELECT count(*) AS total FROM (
            SELECT DISTINCT a.hall, a.dispatch_text
            FROM announcement_examples a
            JOIN dining_halls h ON h.code = a.hall
            WHERE h.event = %s AND a.record_kind = %s
        ) AS distinct_originals
        """,
        (event, ORIGINAL),
    ).fetchone()["total"]
    by_hall = {
        row["hall"]: row["total"]
        for row in conn.execute(
            """
            SELECT a.hall AS hall, count(DISTINCT a.dispatch_text) AS total
            FROM announcement_examples a
            JOIN dining_halls h ON h.code = a.hall
            WHERE h.event = %s AND a.record_kind = %s
            GROUP BY a.hall ORDER BY a.hall
            """,
            (event, ORIGINAL),
        ).fetchall()
    }
    return {"original_record_count": original_records,
            "valid_original_count": valid_originals,
            "copy_record_count": copies,
            "original_count_by_hall": by_hall}


def _serialize(row):
    return {
        "reference": row["reference"],
        "hall": row["hall"],
        "hall_name": row["hall_name"],
        "dispatch_text": row["dispatch_text"],
        "record_kind": row["record_kind"],
        "batch_ref": row["batch_ref"],
        "source_reference": row["source_reference"],
        "copy_index": row["copy_index"],
    }


def list_records(conn, event, *, kind="all", hall=None, text=None, batch_ref=None,
                 limit=REVIEW_WINDOW):
    if kind not in ("all", ORIGINAL, COPY):
        raise DomainError(422, "record kind must be 'all', 'original' or 'copy'")
    where = ["h.event = %s"]
    params = [event]
    if kind != "all":
        where.append("a.record_kind = %s")
        params.append(kind)
    if hall is not None:
        where.append("a.hall = %s")
        params.append(hall)
    if text is not None:
        where.append("a.dispatch_text = %s")
        params.append(text)
    if batch_ref is not None:
        where.append("a.batch_ref = %s")
        params.append(batch_ref)
    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT a.reference,a.hall,h.hall_name,a.dispatch_text,a.record_kind,
               a.batch_ref,a.source_reference,a.copy_index
        FROM announcement_examples a
        JOIN dining_halls h ON h.code = a.hall
        WHERE {' AND '.join(where)}
        ORDER BY CASE a.record_kind WHEN 'original' THEN 0 ELSE 1 END,
                 a.hall, a.reference
        LIMIT %s
        """,
        params,
    ).fetchall()
    records = [_serialize(row) for row in rows]
    return {"event": event, "kind": kind, "count": len(records), "records": records}


def same_text_checkback(conn, event, text):
    """Return exact same-text originals and photocopies in separate lists."""
    if not text:
        raise DomainError(422, "A placard text is required for same-text checkback")
    rows = conn.execute(
        """
        SELECT a.reference,a.hall,h.hall_name,a.dispatch_text,a.record_kind,
               a.batch_ref,a.source_reference,a.copy_index
        FROM announcement_examples a
        JOIN dining_halls h ON h.code = a.hall
        WHERE h.event = %s AND a.dispatch_text = %s
        ORDER BY CASE a.record_kind WHEN 'original' THEN 0 ELSE 1 END,
                 a.source_reference, a.copy_index, a.reference
        """,
        (event, text),
    ).fetchall()
    originals, copies = [], []
    for row in rows:
        item = _serialize(row)
        (originals if row["record_kind"] == ORIGINAL else copies).append(item)
    matched_halls = sorted({item["hall"] for item in originals})
    if len(originals) == 1:
        advice = {
            "policy": "onsite_decision",
            "reason": "single_same_text_original",
            "matched_hall": originals[0]["hall"],
            "matched_hall_name": originals[0]["hall_name"],
            "decision": None,
        }
    elif len(originals) > 1:
        advice = {"policy": "corroborated_originals", "reason": "multiple_same_text_originals",
                  "matched_halls": matched_halls, "decision": None}
    else:
        advice = {"policy": "no_same_text_original", "reason": "no_matching_original",
                  "matched_hall": None, "matched_hall_name": None, "decision": None}
    return {
        "query_text": text,
        "originals": originals,
        "copies": copies,
        "original_count": len(originals),
        "copy_count": len(copies),
        "hall_name_advice": advice,
    }


def _resolve_sources(conn, event, sources):
    """Load the original announcements a supplement batch reproduces."""
    if not sources:
        raise DomainError(422, "Supplement batch requires at least one source original")
    unique_refs = list(dict.fromkeys(sources))
    rows = conn.execute(
        """
        SELECT a.reference,a.hall,a.dispatch_text,a.record_kind
        FROM announcement_examples a
        JOIN dining_halls h ON h.code = a.hall
        WHERE h.event = %s AND a.reference = ANY(%s)
        """,
        (event, unique_refs),
    ).fetchall()
    found = {row["reference"]: row for row in rows}
    missing = [ref for ref in unique_refs if ref not in found]
    if missing:
        raise DomainError(404, f"Source announcement not found in this banquet: {', '.join(missing)}")
    not_original = [ref for ref, row in found.items() if row["record_kind"] != ORIGINAL]
    if not_original:
        raise DomainError(409, f"Photocopies can only reproduce original announcements: {', '.join(not_original)}")
    return [found[ref] for ref in unique_refs]


def import_batch(conn, event, payload, actor):
    """Record a late supplement batch: each source original is copied N times.

    The operation is idempotent by deterministic copy reference and the
    ``(batch_ref, source_reference, copy_index)`` identity.  Replaying a batch
    after a retry neither inserts rows nor changes the effective original count.
    """
    batch_ref = payload.batch_ref
    items = []
    if payload.sources:
        copy_sets = payload.copy_sets if payload.copy_sets is not None else 1
        items = [(ref, copy_sets) for ref in payload.sources]
    else:
        items = [(item.source_reference, item.copies) for item in payload.items]
    if not items:
        raise DomainError(422, "Supplement batch requires sources or items")

    sources = _resolve_sources(conn, event, [ref for ref, _ in items])
    copies_per_source = dict(items)
    total_copy_rows = sum(copies_per_source[row["reference"]] for row in sources)
    if total_copy_rows > 10000:
        raise DomainError(422, "A single supplement batch may contain at most 10000 photocopies")

    existing = conn.execute(
        "SELECT count(*) AS total FROM announcement_examples WHERE batch_ref=%s AND record_kind=%s",
        (batch_ref, COPY),
    ).fetchone()["total"]

    conn.execute(
        """
        INSERT INTO announcement_batches(batch_ref,event,copy_sets,source_count,copy_count,note,received_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(batch_ref) DO UPDATE
            SET copy_sets=EXCLUDED.copy_sets,
                source_count=EXCLUDED.source_count,
                copy_count=EXCLUDED.copy_count,
                note=COALESCE(EXCLUDED.note, announcement_batches.note)
        """,
        (batch_ref, event,
         max(copies for _, copies in items),
         len(sources), total_copy_rows, payload.note, actor),
    )

    copy_rows = []
    for source in sources:
        for index in range(1, copies_per_source[source["reference"]] + 1):
            reference = f"{batch_ref}-C{index:02d}-{source['reference']}"
            copy_rows.append((
                reference, source["hall"], source["dispatch_text"], COPY,
                batch_ref, source["reference"], index,
            ))
    with conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO announcement_examples
                (reference,hall,dispatch_text,record_kind,batch_ref,source_reference,copy_index)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING
            """,
            copy_rows,
        )

    stored = conn.execute(
        "SELECT count(*) AS total FROM announcement_examples WHERE batch_ref=%s AND record_kind=%s",
        (batch_ref, COPY),
    ).fetchone()["total"]
    conn.execute(
        "UPDATE announcement_batches SET copy_count=%s WHERE batch_ref=%s",
        (stored, batch_ref),
    )
    return {
        "batch_ref": batch_ref,
        "event": event,
        "source_count": len(sources),
        "copy_sets": max(copies for _, copies in items),
        "copy_rows": stored,
        "inserted": max(0, stored - existing),
        "duplicated": min(existing, stored),
        "replayed": existing > 0,
        "record_kind": COPY,
    }
