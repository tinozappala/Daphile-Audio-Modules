"""Side-effect free wrapper for one catalog sample. Call only with read-only functions."""
from time import monotonic


def probe(sequence, scan_state, search, emit, clock=monotonic):
    def timed(stage, fn):
        start = clock()
        error = None
        try:
            return fn()
        except Exception as exc:
            error = type(exc).__name__
            raise
        finally:
            emit("rpc_stage", sequence=sequence, stage=stage, error=error,
                 elapsed_ms=round((clock()-start)*1000, 3))

    first = timed("scan_before", scan_state)
    result = timed("titles", search)
    last = timed("scan_after", scan_state)
    return first, result, last


def test():
    stages = ("scan_before", "titles", "scan_after")
    for fail in range(4):
        rows = []
        def emit(event, **kw):
            rows.append(kw)
        def fake():
            if len(rows) == fail:
                raise TimeoutError("do not log this")
            return len(rows)
        try:
            result = probe(1, fake, fake, emit)
        except TimeoutError:
            assert fail < 3 and rows[-1]["error"] == "TimeoutError"
        else:
            assert fail == 3 and result == (0, 1, 2)
        assert [x["stage"] for x in rows] == list(stages[:fail+1])
        assert all(x["error"] is None for x in rows[:fail])
        assert "do not log" not in repr(rows)
    print("Three timeout paths and one complete query passed")


if __name__ == "__main__":
    test()
