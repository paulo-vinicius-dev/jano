import jano.cli


def soma_inteiros(x: int, y: int) -> int:
    return x + y


def test_smoke() -> None:
    assert soma_inteiros(1, 2) == 3


def test_pacote_importa() -> None:
    assert callable(jano.cli.app)
