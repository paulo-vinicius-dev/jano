def sum(x: int, y: int) -> int:
    return x + y


def test_smoke() -> None:
    assert sum(1, 2) == 3
