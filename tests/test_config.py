import pytest
from pydantic import ValidationError

from app.config import Settings


def test_short_jwt_secret_is_rejected_without_being_echoed() -> None:
    secret = "s" * 31

    with pytest.raises(ValidationError) as error:
        Settings(jwt_secret=secret)

    assert "jwt_secret" in str(error.value)
    assert secret[:8] not in str(error.value)
