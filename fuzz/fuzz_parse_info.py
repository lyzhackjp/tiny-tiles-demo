from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hypothesis import strategies as st

from tiny_tiles.cli import TinyTilesError, _parse_info

DURATION_SECONDS = 60.0
INFO_URL = "https://example.org/iiif/2/example/info.json"

JSON_SCALAR = (
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=True, allow_infinity=True)
    | st.text(max_size=40)
)
JSON_VALUE = st.recursive(
    JSON_SCALAR,
    lambda children: (
        st.lists(children, max_size=4)
        | st.dictionaries(st.text(max_size=20), children, max_size=4)
    ),
    max_leaves=8,
)

OPTIONAL_FIELDS = {
    "width": JSON_VALUE,
    "height": JSON_VALUE,
    "id": JSON_VALUE,
    "@id": JSON_VALUE,
    "protocol": JSON_VALUE,
    "type": JSON_VALUE,
    "@context": JSON_VALUE,
    "tiles": JSON_VALUE,
}
INFO_SHAPED = st.fixed_dictionaries({}, optional=OPTIONAL_FIELDS)
VALID_OPTIONAL_FIELDS = {
    key: value
    for key, value in OPTIONAL_FIELDS.items()
    if key not in {"width", "height", "id"}
}
VALID_REQUIRED_FIELDS = st.fixed_dictionaries(
    {
        "width": st.integers(min_value=1, max_value=1_000_000),
        "height": st.integers(min_value=1, max_value=1_000_000),
        "id": st.text(min_size=1, max_size=40).filter(
            lambda text: bool(text.strip())
        ),
    },
    optional=VALID_OPTIONAL_FIELDS,
)
STRATEGY = st.one_of(JSON_VALUE, INFO_SHAPED, VALID_REQUIRED_FIELDS)


def main() -> int:
    deadline = time.monotonic() + DURATION_SECONDS
    examples = 0
    started = time.monotonic()

    while True:
        if time.monotonic() >= deadline:
            break
        value = STRATEGY.example()
        examples += 1
        if not isinstance(value, dict):
            continue
        try:
            _parse_info(value, INFO_URL)
        except TinyTilesError:
            continue
        except Exception as exc:  # noqa: BLE001
            elapsed = time.monotonic() - started
            print(
                f"CRASH after {examples} examples / {elapsed:.1f}s: "
                f"{type(exc).__name__}: {exc}"
            )
            print("INPUT_JSON:")
            print(
                json.dumps(
                    value,
                    ensure_ascii=False,
                    indent=2,
                    allow_nan=True,
                )
            )
            return 1

    elapsed = time.monotonic() - started
    print(
        f"NO_CRASH examples={examples} duration={elapsed:.1f}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
