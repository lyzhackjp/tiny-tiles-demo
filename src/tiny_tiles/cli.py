from __future__ import annotations

import argparse
import io
import math
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from PIL import Image, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = None

DEFAULT_TIMEOUT = 30.0
DEFAULT_RETRIES = 3
USER_AGENT = "tiny-tiles/0.1 (IIIF Image API tile downloader)"


class TinyTilesError(Exception):
    pass


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tiny-tiles",
        description="下载 IIIF Image API 2/3 的最高分辨率瓦片并拼接成整图。",
    )
    parser.add_argument("url", help="IIIF 图像的 info.json 网址")
    parser.add_argument(
        "-o",
        "--output",
        default="output.jpg",
        help="输出文件路径，支持 .jpg/.jpeg/.png，默认 output.jpg",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"单次请求超时秒数，默认 {DEFAULT_TIMEOUT:g}",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"网络请求失败时的总尝试次数，默认 {DEFAULT_RETRIES}",
    )
    return parser


def _normalize_info_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise TinyTilesError(
            f"【解析网址】不是有效的 http/https 网址：{url!r}。"
            "请提供形如 https://example.org/iiif/image/info.json 的地址。"
        )
    path = parts.path.rstrip("/")
    if not path.endswith("/info.json"):
        path = f"{path}/info.json"
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


def _request(
    session: requests.Session,
    url: str,
    *,
    step: str,
    timeout: float,
    attempts: int,
    accept: str | None = None,
) -> requests.Response:
    headers = {"Accept": accept} if accept else {}
    last_error = "未知网络错误"
    for attempt in range(1, attempts + 1):
        try:
            response = session.get(url, timeout=timeout, headers=headers)
        except requests.Timeout:
            last_error = f"请求超时（超过 {timeout:g} 秒）"
        except requests.RequestException as exc:
            last_error = f"网络请求失败（{exc.__class__.__name__}: {exc}）"
        else:
            if response.status_code == 200:
                return response
            if response.status_code in (429, 500, 502, 503, 504) and attempt < attempts:
                time.sleep(min(2 ** (attempt - 1), 5))
                continue
            raise TinyTilesError(
                f"【{step}】服务器返回 HTTP {response.status_code} {response.reason}，"
                f"网址：{url}"
            )
        if attempt < attempts:
            time.sleep(min(2 ** (attempt - 1), 5))

    raise TinyTilesError(
        f"【{step}】{last_error}，已尝试 {attempts} 次，网址：{url}"
    )


def _fetch_info(
    session: requests.Session, info_url: str, *, timeout: float, attempts: int
) -> dict[str, Any]:
    response = _request(
        session,
        info_url,
        step="获取 info.json",
        timeout=timeout,
        attempts=attempts,
        accept="application/json",
    )
    try:
        info = response.json()
    except ValueError:
        snippet = response.text[:200].replace("\n", " ")
        raise TinyTilesError(
            "【解析 info.json】服务器返回的内容不是合法 JSON，"
            f"前 200 个字符：{snippet!r}"
        ) from None
    if not isinstance(info, dict):
        raise TinyTilesError(
            "【解析 info.json】返回的 JSON 顶层不是对象，"
            "无法读取 IIIF 图像信息。"
        )
    return info


def _parse_info(info: dict[str, Any], info_url: str) -> dict[str, Any]:
    protocol = info.get("protocol")
    if protocol and not str(protocol).startswith("http://iiif.io/api/image"):
        raise TinyTilesError(
            f"【解析 info.json】protocol 字段为 {protocol!r}，"
            "这不是 IIIF Image API 2 或 3 的图像服务。"
        )

    try:
        width = int(info["width"])
        height = int(info["height"])
    except (KeyError, TypeError, ValueError):
        raise TinyTilesError(
            "【解析 info.json】缺少有效的 width 或 height 字段，"
            "无法确定整图尺寸。"
        ) from None
    if width <= 0 or height <= 0:
        raise TinyTilesError(
            f"【解析 info.json】width/height 必须为正整数，"
            f"当前为 {width}×{height}。"
        )

    base_value = info.get("id") or info.get("@id")
    if not isinstance(base_value, str) or not base_value.strip():
        raise TinyTilesError(
            "【解析 info.json】缺少 id 或 @id 字段，无法拼接瓦片请求地址。"
        )
    base = urljoin(info_url, base_value.strip()).rstrip("/")

    context = info.get("@context")
    context_text = " ".join(context) if isinstance(context, list) else str(context or "")
    image_type = str(info.get("type", ""))
    if image_type == "ImageService3" or (
        image_type != "ImageService2" and "/3/" in context_text
    ):
        version = 3
    elif image_type == "ImageService2" or "/2/" in context_text:
        version = 2
    else:
        version = 3 if "id" in info and "@id" not in info else 2

    return {
        "width": width,
        "height": height,
        "base": base,
        "version": version,
    }


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _scale_factors(entry: dict[str, Any]) -> list[int]:
    raw = entry.get("scaleFactors")
    if raw is None:
        raw = entry.get("scale_factors")
    if not isinstance(raw, (list, tuple)):
        return []
    factors: list[int] = []
    for item in raw:
        factor = _positive_int(item)
        if factor is not None:
            factors.append(factor)
    return factors


def _select_tile_config(
    info: dict[str, Any],
) -> tuple[int, int, int] | None:
    tiles = info.get("tiles")
    if tiles is None or tiles == []:
        return None
    if not isinstance(tiles, list):
        raise TinyTilesError(
            "【解析 info.json】tiles 字段不是数组，无法读取瓦片配置。"
        )

    configs: list[tuple[int, int, list[int]]] = []
    for entry in tiles:
        if not isinstance(entry, dict):
            continue
        tile_width = _positive_int(entry.get("width"))
        tile_height = _positive_int(entry.get("height", tile_width))
        if tile_width is None or tile_height is None:
            continue
        factors = _scale_factors(entry)
        if factors:
            configs.append((tile_width, tile_height, factors))

    if not configs:
        raise TinyTilesError(
            "【解析 info.json】tiles 字段中没有可用的 width、height 或 "
            "scaleFactors，无法计算瓦片网格。"
        )

    all_factors = {factor for _, _, factors in configs for factor in factors}
    target_factor = 1 if 1 in all_factors else min(all_factors)
    eligible = [config for config in configs if target_factor in config[2]]
    tile_width, tile_height, _ = max(
        eligible, key=lambda config: (config[0] * config[1], config[0], config[1])
    )
    return tile_width, tile_height, target_factor


def _open_image(content: bytes, *, step: str, url: str) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(content))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise TinyTilesError(
            f"【{step}】下载到的内容不是有效图片，原因：{exc}，网址：{url}"
        ) from None
    return image


def _download_full_image(
    session: requests.Session,
    parsed: dict[str, Any],
    *,
    timeout: float,
    attempts: int,
) -> Image.Image:
    width = parsed["width"]
    height = parsed["height"]
    size = "max" if parsed["version"] == 3 else "full"
    url = f"{parsed['base']}/full/{size}/0/default.jpg"
    response = _request(
        session,
        url,
        step="下载整图",
        timeout=timeout,
        attempts=attempts,
        accept="image/*",
    )
    image = _open_image(response.content, step="下载整图", url=url)
    if image.size != (width, height):
        raise TinyTilesError(
            "【下载整图】服务器返回的图片尺寸为 "
            f"{image.size[0]}×{image.size[1]}，与 info.json 中的 "
            f"{width}×{height} 不一致。"
        )
    return image.convert("RGB")


def _download_tiles(
    session: requests.Session,
    parsed: dict[str, Any],
    tile_width: int,
    tile_height: int,
    scale_factor: int,
    *,
    timeout: float,
    attempts: int,
) -> Image.Image:
    width = parsed["width"]
    height = parsed["height"]
    base = parsed["base"]

    scaled_width = math.ceil(width / scale_factor)
    scaled_height = math.ceil(height / scale_factor)
    columns = math.ceil(scaled_width / tile_width)
    rows = math.ceil(scaled_height / tile_height)
    total = columns * rows

    canvas = Image.new("RGB", (scaled_width, scaled_height), (255, 255, 255))
    done = 0
    finished = False
    try:
        for row in range(rows):
            for column in range(columns):
                x_scaled = column * tile_width
                y_scaled = row * tile_height
                out_width = min(tile_width, scaled_width - x_scaled)
                out_height = min(tile_height, scaled_height - y_scaled)

                x = x_scaled * scale_factor
                y = y_scaled * scale_factor
                region_width = min(out_width * scale_factor, width - x)
                region_height = min(out_height * scale_factor, height - y)
                if region_width <= 0 or region_height <= 0:
                    raise TinyTilesError(
                        "【计算瓦片】第 "
                        f"{row + 1} 行第 {column + 1} 列超出图像范围，"
                        "info.json 的尺寸或瓦片配置可能不一致。"
                    )

                region = f"{x},{y},{region_width},{region_height}"
                size = f"{out_width},{out_height}"
                url = f"{base}/{region}/{size}/0/default.jpg"
                response = _request(
                    session,
                    url,
                    step="下载瓦片",
                    timeout=timeout,
                    attempts=attempts,
                    accept="image/*",
                )
                image = _open_image(response.content, step="下载瓦片", url=url)
                if image.size != (out_width, out_height):
                    raise TinyTilesError(
                        "【下载瓦片】第 "
                        f"{row + 1} 行第 {column + 1} 列尺寸不符："
                        f"期望 {out_width}×{out_height}，"
                        f"实际 {image.size[0]}×{image.size[1]}，网址：{url}"
                    )
                canvas.paste(image.convert("RGB"), (x_scaled, y_scaled))
                done += 1
                sys.stderr.write(f"\r[下载瓦片] {done}/{total}   ")
                sys.stderr.flush()
        finished = True
    finally:
        if not finished:
            sys.stderr.write("\n")
            sys.stderr.flush()
    sys.stderr.write("\n")
    return canvas


def _save_image(image: Image.Image, output: Path) -> None:
    suffix = output.suffix.lower()
    if suffix in (".jpg", ".jpeg"):
        image_format = "JPEG"
        save_options: dict[str, Any] = {"quality": 90}
    elif suffix == ".png":
        image_format = "PNG"
        save_options = {}
    else:
        raise TinyTilesError(
            f"【保存图片】不支持输出扩展名 {output.suffix!r}，"
            "请使用 .jpg、.jpeg 或 .png。"
        )

    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        if image_format == "JPEG" and image.mode != "RGB":
            image = image.convert("RGB")
        image.save(output, format=image_format, **save_options)
    except OSError as exc:
        raise TinyTilesError(
            f"【保存图片】无法写入 {output}，原因：{exc}。"
            "请检查路径是否存在、是否有写权限以及磁盘空间是否充足。"
        ) from None


def run(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.timeout <= 0:
        print("错误：--timeout 必须大于 0。", file=sys.stderr)
        return 2
    if args.retries < 1:
        print("错误：--retries 必须至少为 1。", file=sys.stderr)
        return 2

    try:
        info_url = _normalize_info_url(args.url)
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT})

        info = _fetch_info(
            session, info_url, timeout=args.timeout, attempts=args.retries
        )
        parsed = _parse_info(info, info_url)
        tile_config = _select_tile_config(info)

        if tile_config is None:
            print(
                "[提示] info.json 中没有 tiles 配置，改为请求整图。",
                file=sys.stderr,
            )
            image = _download_full_image(
                session, parsed, timeout=args.timeout, attempts=args.retries
            )
        else:
            tile_width, tile_height, scale_factor = tile_config
            print(
                "[信息] "
                f"{parsed['width']}×{parsed['height']}，"
                f"瓦片 {tile_width}×{tile_height}，"
                f"缩放因子 {scale_factor}。",
                file=sys.stderr,
            )
            image = _download_tiles(
                session,
                parsed,
                tile_width,
                tile_height,
                scale_factor,
                timeout=args.timeout,
                attempts=args.retries,
            )

        output = Path(args.output)
        _save_image(image, output)
    except TinyTilesError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(
            "\n错误：【运行】已被用户中断，未保存完整图片。",
            file=sys.stderr,
        )
        return 130
    except Exception as exc:  # noqa: BLE001
        print(
            "错误：【运行】发生未预期的异常："
            f"{exc.__class__.__name__}: {exc}。"
            "请把这条信息反馈给开发者。",
            file=sys.stderr,
        )
        return 1

    print(f"完成：已保存到 {output.resolve()}（{image.size[0]}×{image.size[1]}）")
    return 0


def main() -> int:
    return run()
