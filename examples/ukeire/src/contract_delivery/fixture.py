"""TPC H fixture selection, used only while preparing candidates."""

REVISION_SOURCES = {
    0: ("tpch_raw", "tpch_raw"),
    1: ("tpch_corrected_source", "tpch_raw"),
    2: ("tpch_corrected_source", "tpch_corrected_source"),
}


def sources_for_revision(revision: int) -> tuple[str, str]:
    try:
        return REVISION_SOURCES[revision]
    except KeyError as error:
        raise ValueError(f"Fixture has no candidate revision {revision}") from error
