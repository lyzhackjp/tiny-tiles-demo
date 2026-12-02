from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tile:
    row: int
    column: int
    x: int
    y: int
    width: int
    height: int
    region_x: int
    region_y: int
    region_width: int
    region_height: int


@dataclass(frozen=True)
class TileGrid:
    width: int
    height: int
    scaled_width: int
    scaled_height: int
    columns: int
    rows: int
    tiles: tuple[Tile, ...]


def compute_tile_grid(
    width: int,
    height: int,
    tile_width: int,
    tile_height: int,
    scale_factor: int = 1,
) -> TileGrid:
    if min(width, height, tile_width, tile_height, scale_factor) <= 0:
        raise ValueError(
            "width、height、tile_width、tile_height 和 scale_factor "
            "必须为正整数。"
        )

    scaled_width = (width + scale_factor - 1) // scale_factor
    scaled_height = (height + scale_factor - 1) // scale_factor
    columns = (scaled_width + tile_width - 1) // tile_width
    rows = (scaled_height + tile_height - 1) // tile_height

    tiles: list[Tile] = []
    for row in range(rows):
        for column in range(columns):
            x = column * tile_width
            y = row * tile_height
            out_width = min(tile_width, scaled_width - x)
            out_height = min(tile_height, scaled_height - y)
            region_x = x * scale_factor
            region_y = y * scale_factor
            region_width = min(out_width * scale_factor, width - region_x)
            region_height = min(out_height * scale_factor, height - region_y)
            tiles.append(
                Tile(
                    row=row,
                    column=column,
                    x=x,
                    y=y,
                    width=out_width,
                    height=out_height,
                    region_x=region_x,
                    region_y=region_y,
                    region_width=region_width,
                    region_height=region_height,
                )
            )

    return TileGrid(
        width=width,
        height=height,
        scaled_width=scaled_width,
        scaled_height=scaled_height,
        columns=columns,
        rows=rows,
        tiles=tuple(tiles),
    )
