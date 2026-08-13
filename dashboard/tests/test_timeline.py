from __future__ import annotations

from saferoll_dashboard import timeline


def test_known_events_get_readable_labels() -> None:
    assert timeline.label_for("previous_version_restored") == "Previous version restored"


def test_unknown_events_fall_back_to_their_raw_name() -> None:
    assert timeline.label_for("something_new") == "something_new"
    assert timeline.tone_for("something_new") == "neutral"


def test_failure_events_are_toned_bad() -> None:
    assert timeline.tone_for("smoke_checks_failed") == "bad"
    assert timeline.tone_for("rollout_failed") == "bad"


def test_rollback_is_a_warning_not_a_failure() -> None:
    """A verified rollback means the safety net worked, which isn't a red."""
    assert timeline.tone_for("rollback_initiated") == "warn"
    assert timeline.status_tone("rolled_back") == "warn"


def test_every_writable_status_has_a_tone() -> None:
    from saferoll_dashboard.store import VALID_STATUSES

    for status in VALID_STATUSES:
        assert timeline.status_tone(status) != "neutral" or status == "deploying"


def test_status_labels_lose_the_underscore() -> None:
    assert timeline.status_label("rolled_back") == "rolled back"


def test_timestamps_render_as_readable_utc() -> None:
    assert timeline.format_timestamp("2026-08-13T18:04:05+00:00") == "2026-08-13 18:04:05 UTC"


def test_missing_timestamp_renders_as_a_dash() -> None:
    assert timeline.format_timestamp(None) == "-"


def test_unparseable_timestamp_is_shown_as_is() -> None:
    assert timeline.format_timestamp("not a date") == "not a date"


def test_duration_under_a_minute_is_seconds() -> None:
    assert (
        timeline.format_duration("2026-08-13T18:00:00+00:00", "2026-08-13T18:00:42+00:00") == "42s"
    )


def test_duration_over_a_minute_splits_out_minutes() -> None:
    assert (
        timeline.format_duration("2026-08-13T18:00:00+00:00", "2026-08-13T18:02:07+00:00")
        == "2m 7s"
    )


def test_duration_of_an_unfinished_deployment_is_a_dash() -> None:
    assert timeline.format_duration("2026-08-13T18:00:00+00:00", None) == "-"
