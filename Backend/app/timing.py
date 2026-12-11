from contextvars import ContextVar

bag: ContextVar[dict | None] = ContextVar("request_timings", default=None)


def add(name: str, milliseconds: float) -> None:
    current = bag.get()
    if current is None:
        return
    current[name] = current.get(name, 0) + milliseconds
