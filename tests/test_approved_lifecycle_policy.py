from app.contracts.approved_schema import BedStatus
from app.services.approved_bed_lifecycle import ALLOWED_TRANSITIONS


def test_approved_bed_lifecycle_transition_matrix_matches_owner_approval():
    assert ALLOWED_TRANSITIONS == {
        BedStatus.AVAILABLE: frozenset({
            BedStatus.RESERVED,
            BedStatus.OCCUPIED,
            BedStatus.CLEANING,
            BedStatus.MAINTENANCE,
            BedStatus.UNAVAILABLE,
        }),
        BedStatus.RESERVED: frozenset({
            BedStatus.OCCUPIED,
            BedStatus.AVAILABLE,
        }),
        BedStatus.OCCUPIED: frozenset({BedStatus.CLEANING}),
        BedStatus.CLEANING: frozenset({
            BedStatus.AVAILABLE,
            BedStatus.MAINTENANCE,
            BedStatus.UNAVAILABLE,
        }),
        BedStatus.MAINTENANCE: frozenset({
            BedStatus.AVAILABLE,
            BedStatus.UNAVAILABLE,
        }),
        BedStatus.UNAVAILABLE: frozenset({
            BedStatus.AVAILABLE,
            BedStatus.MAINTENANCE,
        }),
    }


def test_approved_bed_lifecycle_has_no_direct_occupied_to_available_transition():
    assert BedStatus.AVAILABLE not in ALLOWED_TRANSITIONS[BedStatus.OCCUPIED]
    assert BedStatus.OCCUPIED not in ALLOWED_TRANSITIONS[BedStatus.CLEANING]
    assert BedStatus.OCCUPIED not in ALLOWED_TRANSITIONS[BedStatus.MAINTENANCE]
