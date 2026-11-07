from swimresults.platform.runtime_metrics import RuntimeMetrics


def test_runtime_metrics_sample_process_cpu_and_memory_on_demand() -> None:
    metrics = RuntimeMetrics()
    metrics.activate()
    snapshot = metrics.sample()

    assert snapshot["cpu_percent"] >= 0
    assert snapshot["cpu_time_ms"] >= 0
    assert snapshot["sample_interval_ms"] >= 0
    assert snapshot["memory_bytes"] > 0
    assert snapshot["memory_mb"] > 0
