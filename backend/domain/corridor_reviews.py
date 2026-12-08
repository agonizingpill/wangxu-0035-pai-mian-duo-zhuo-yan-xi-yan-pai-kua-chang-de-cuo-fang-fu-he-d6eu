"""Queue a review for a physical placard and retain roster or sighting context."""
from core.errors import DomainError
from core.jobs import enqueue
from domain import announcement_records
from domain.event_book import editable
from domain.floor_state import for_event
from domain.hall_text_model import classify
from domain.placards import card


def submit(conn, code):
    plate = card(conn, code)
    editable(conn, plate["event"])
    return enqueue(conn, "review_banquet_placard", {"placard": code})


def calculate(conn, code):
    plate = card(conn, code)
    event = editable(conn, plate["event"])
    review = next(row for row in for_event(conn, plate["event"], event["active_edition"])
                  if row["guest_code"] == plate["guest_code"])
    if review["expected"] is None:
        raise DomainError(409, "Removed guest has no text on this roster edition; send the card to storage")
    query_text = review["expected"]["placard_text"]
    # Only distinct same-text originals train the model; photocopies are never
    # loaded into the classifier, so even thousands of copies cannot move scores.
    rows = announcement_records.training_rows(conn, plate["event"])
    summary = announcement_records.record_counts(conn, plate["event"])
    checkback = announcement_records.same_text_checkback(conn, plate["event"], query_text)
    return {
        "placard": code,
        "edition": event["active_edition"],
        "status": review["status"],
        "expected_hall": review["expected"]["hall"],
        "observed_hall": review["found"]["observed_hall"],
        **classify(rows, query_text),
        "training_summary": summary,
        "valid_original_count": summary["valid_original_count"],
        "copy_record_count": summary["copy_record_count"],
        "same_text_checkback": checkback,
    }
