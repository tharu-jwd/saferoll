from demo_service.config import Settings
from demo_service.degraded import DegradedController, DegradedFailure


def test_healthy_mode_never_degrades() -> None:
    controller = DegradedController(Settings(mode="healthy", degraded_fail_every_n=1))
    for _ in range(10):
        controller.maybe_degrade()  # should never raise


def test_degraded_mode_fails_every_nth_request() -> None:
    settings = Settings(mode="degraded", degraded_fail_every_n=3, degraded_latency_ms=0)
    controller = DegradedController(settings)

    outcomes = []
    for _ in range(9):
        try:
            controller.maybe_degrade()
            outcomes.append("ok")
        except DegradedFailure:
            outcomes.append("fail")

    assert outcomes == ["ok", "ok", "fail", "ok", "ok", "fail", "ok", "ok", "fail"]


def test_degraded_failure_carries_request_number() -> None:
    settings = Settings(mode="degraded", degraded_fail_every_n=1, degraded_latency_ms=0)
    controller = DegradedController(settings)

    try:
        controller.maybe_degrade()
    except DegradedFailure as exc:
        assert exc.request_number == 1
    else:
        raise AssertionError("expected DegradedFailure on the first request")


def test_degraded_mode_is_deterministic_across_instances() -> None:
    settings = Settings(mode="degraded", degraded_fail_every_n=4, degraded_latency_ms=0)

    def run(controller: DegradedController) -> list[str]:
        outcomes = []
        for _ in range(8):
            try:
                controller.maybe_degrade()
                outcomes.append("ok")
            except DegradedFailure:
                outcomes.append("fail")
        return outcomes

    assert run(DegradedController(settings)) == run(DegradedController(settings))
