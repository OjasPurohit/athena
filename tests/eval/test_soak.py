"""Short-mode tests for the long-duration bounded-memory probe."""
from eval.harness.soak import run_soak


def test_short_soak_reports_bounds_and_samples(tmp_path):
    output = tmp_path / "soak.json"
    result = run_soak(duration_seconds=0.4, sample_interval=0.1, output_path=output)
    assert result["events"] > 0
    assert result["samples"]
    assert result["bounds"]["active_sessions"] <= 64
    assert result["bounds"]["campaigns"] <= 32
    assert result["bounds"]["event_ids"] <= 8192
    assert result["status"] == "completed"
    assert output.exists()
