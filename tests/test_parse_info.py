import pytest

from tiny_tiles.cli import TinyTilesError, _parse_info


def test_parse_info_tolerates_non_string_context_items() -> None:
    info = {
        "id": (
            "\u0017o\u00f7\u00aa\U0001b6cd\u000b*\u00f3$\u00e2-"
            "\u00f7\u0005\"\u00e8\u00fe"
        ),
        "width": 46,
        "height": 465,
        "@context": [
            9296764504,
            -4.508769561030296e16,
            808820,
            -89572588831821135872,
        ],
        "tiles": [],
    }

    parsed = _parse_info(
        info, "https://example.org/iiif/2/example/info.json"
    )

    assert parsed["width"] == 46
    assert parsed["height"] == 465
    assert parsed["version"] == 3


def test_parse_info_rejects_infinite_width() -> None:
    info = {
        "type": [[572, False, False]],
        "@context": {},
        "id": {},
        "tiles": {
            "a": 1.7630303866092763e181,
            "b": -2.1018107364559786e-16,
        },
        "width": float("-inf"),
        "protocol": {},
        "@id": [],
        "height": {},
    }

    with pytest.raises(TinyTilesError, match="width"):
        _parse_info(
            info, "https://example.org/iiif/2/example/info.json"
        )


def test_parse_info_rejects_malformed_id_url() -> None:
    info = {
        "width": 1,
        "height": 1,
        "id": "http://[::1",
    }

    with pytest.raises(TinyTilesError, match="id"):
        _parse_info(
            info, "https://example.org/iiif/2/example/info.json"
        )
