from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text
from sqlalchemy.engine import Engine


def test_ticket_number_sequence_is_concurrency_safe(test_engine: Engine) -> None:
    statement = text(
        "SELECT 'DMC-' || lpad(nextval('ticket_number_seq')::text, 6, '0')"
    )

    def next_ticket_number() -> str:
        with test_engine.connect() as connection:
            return connection.execute(statement).scalar_one()

    with ThreadPoolExecutor(max_workers=8) as executor:
        numbers = list(executor.map(lambda _: next_ticket_number(), range(24)))

    assert len(numbers) == len(set(numbers))
    assert all(
        number.startswith("DMC-") and len(number) == 10 for number in numbers
    )
