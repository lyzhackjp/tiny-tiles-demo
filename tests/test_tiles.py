import math

from hypothesis import given, settings
from hypothesis import strategies as st

from tiny_tiles.tiles import compute_tile_grid

DIMENSION = st.integers(min_value=1, max_value=200)
TILE_SIZE = st.integers(min_value=1, max_value=64)
SCALE_FACTOR = st.integers(min_value=1, max_value=8)


@settings(max_examples=100, deadline=None)
@given(width=DIMENSION, height=DIMENSION, tile=TILE_SIZE)
def test_tile_count_matches_ceil_formula(
    width: int, height: int, tile: int
) -> None:
    grid = compute_tile_grid(width, height, tile, tile)

    expected = math.ceil(width / tile) * math.ceil(height / tile)
    assert len(grid.tiles) == expected
    assert grid.columns * grid.rows == expected


@settings(max_examples=100, deadline=None)
@given(width=DIMENSION, height=DIMENSION, tile=TILE_SIZE)
def test_tile_area_sums_to_image_area(
    width: int, height: int, tile: int
) -> None:
    grid = compute_tile_grid(width, height, tile, tile)

    total_area = sum(tile_item.width * tile_item.height for tile_item in grid.tiles)
    assert total_area == width * height


@settings(max_examples=100, deadline=None)
@given(
    width=DIMENSION,
    height=DIMENSION,
    tile_width=TILE_SIZE,
    tile_height=TILE_SIZE,
    scale_factor=SCALE_FACTOR,
)
def test_scaled_layout_covers_image_without_gaps(
    width: int,
    height: int,
    tile_width: int,
    tile_height: int,
    scale_factor: int,
) -> None:
    grid = compute_tile_grid(
        width, height, tile_width, tile_height, scale_factor
    )

    expected = math.ceil(math.ceil(width / scale_factor) / tile_width) * math.ceil(
        math.ceil(height / scale_factor) / tile_height
    )
    assert len(grid.tiles) == expected
    assert sum(tile_item.width * tile_item.height for tile_item in grid.tiles) == (
        grid.scaled_width * grid.scaled_height
    )
    assert sum(
        tile_item.region_width * tile_item.region_height
        for tile_item in grid.tiles
    ) == width * height
