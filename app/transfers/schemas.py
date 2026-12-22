from typing import Annotated

from pydantic import Field

# cents per operation; strict: 10.5 and "100" are rejected, not coerced
Amount = Annotated[int, Field(strict=True, ge=1, le=100_000_000)]
