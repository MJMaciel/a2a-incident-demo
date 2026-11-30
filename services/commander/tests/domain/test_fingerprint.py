from commander.domain.value_objects.fingerprint import Fingerprint, normalize_message


def test_variable_parts_are_normalized() -> None:
    message = "Timeout after 3012ms calling db-7 (req 9f2c1a7e) from 10.0.0.12:5432"

    assert normalize_message(message) == "timeout after <n>ms calling db-<n> (req <hex>) from <ip>"


def test_uuids_are_normalized_as_a_whole() -> None:
    message = "order 0b44de12-1c2d-4e5f-8a9b-0c1d2e3f4a5b not found"

    assert normalize_message(message) == "order <uuid> not found"


def test_same_error_with_different_numbers_has_the_same_fingerprint() -> None:
    first = Fingerprint.of("payments-api", "timeout after 3012ms (req 9f2c1a7e)")
    second = Fingerprint.of("payments-api", "timeout after 2987ms (req 0b44de12)")

    assert first == second


def test_same_message_in_another_service_is_another_incident() -> None:
    message = "connection pool exhausted"

    assert Fingerprint.of("payments-api", message) != Fingerprint.of("orders-api", message)


def test_different_errors_have_different_fingerprints() -> None:
    oom = Fingerprint.of("payments-api", "OOMKilled")
    timeout = Fingerprint.of("payments-api", "timeout calling db")

    assert oom != timeout
