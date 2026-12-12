"""Pillow 生成 1080×1440 夸克资源卡片图。

深色渐变底、平台标签、自动换行标题、3-5 条要点、浅色圆角分享区，
底部固定三步操作提示。任何渲染异常都返回 False，不向上抛。
"""

from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..models import platform_label

logger = logging.getLogger(__name__)

WIDTH = 1080
HEIGHT = 1440
MARGIN = 72
CONTENT_WIDTH = WIDTH - 2 * MARGIN

BG_TOP = (11, 18, 32)
BG_BOTTOM = (18, 32, 58)
TEXT = (248, 250, 252)
MUTED = (147, 164, 192)
ACCENT = (94, 166, 255)
ACCENT_DEEP = (30, 58, 104)
BOX_BG = (238, 242, 255)
BOX_INK = (11, 18, 32)
BOX_LABEL = (71, 85, 105)
BOX_CODE = (29, 78, 216)
RULE = (203, 213, 225)

_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._\-\u4e00-\u9fff]{1,64}$")
_SAFE_CHAR_RE = re.compile(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+")
_FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def render_card(
    path,
    *,
    title: str,
    subtitle: str,
    lines: list[str],
    share_url: str,
    share_code: str,
    platform: str,
) -> bool:
    """渲染卡片并写入 path，成功返回 True；任何异常返回 False。"""
    try:
        target = _target_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        image = _draw(
            title=title or "",
            subtitle=subtitle or "",
            lines=[str(line) for line in (lines or []) if str(line).strip()],
            share_url=(share_url or "").strip(),
            share_code=(share_code or "").strip(),
            platform=(platform or "").strip(),
        )
        image.save(target, format="PNG", optimize=True)
        return True
    except Exception as exc:  # 卡片图失败不能中断流水线
        logger.warning("卡片图生成失败：%s", exc)
        return False


# ================================================================ 绘制


def _draw(
    *,
    title: str,
    subtitle: str,
    lines: list[str],
    share_url: str,
    share_code: str,
    platform: str,
) -> Image.Image:
    image = _background()
    draw = ImageDraw.Draw(image)

    # 平台标签
    tag_font = _font(True, 28)
    tag_text = platform_label(platform) if platform else "夸克网盘"
    tag_width = _measure(draw, tag_text, tag_font) + 56
    draw.rounded_rectangle((MARGIN, 56, MARGIN + tag_width, 112), radius=28,
                           fill=ACCENT_DEEP, outline=ACCENT, width=2)
    draw.text((MARGIN + 28, 84), tag_text, font=tag_font, fill=ACCENT, anchor="lm")
    if share_url:
        draw.text((WIDTH - MARGIN, 84), "夸克网盘", font=_font(False, 26),
                  fill=MUTED, anchor="rm")

    # 标题
    y = 152
    title_font, title_lines = _fit_title(draw, title, CONTENT_WIDTH, 3)
    title_lh = int(getattr(title_font, "size", 72) * 1.22)
    for line in title_lines:
        draw.text((MARGIN, y), line, font=title_font, fill=TEXT)
        y += title_lh

    # 副标题（与平台标签重复时省略，避免同一行信息出现两次）
    if subtitle and subtitle != tag_text:
        y += 14
        sub_font = _font(False, 36)
        sub_lh = 50
        for line in _limit_lines(draw, subtitle, sub_font, CONTENT_WIDTH, 2):
            draw.text((MARGIN, y), line, font=sub_font, fill=MUTED)
            y += sub_lh

    # 强调短横线
    y += 30
    draw.rounded_rectangle((MARGIN, y, MARGIN + 88, y + 8), radius=4, fill=ACCENT)
    y += 40

    # 分享区先算高度，再决定要点能占多少空间
    url_font = _font(False, 34)
    url_lines = (
        _limit_lines(draw, share_url, url_font, CONTENT_WIDTH - 96, 4)
        if share_url
        else []
    )
    code_font = _font(True, 42)
    label_font = _font(True, 26)
    url_lh = 46
    code_h = 56
    box_pad = 44
    box_height = (
        box_pad * 2
        + 32
        + 14
        + max(1, len(url_lines)) * url_lh
        + 18
        + code_h
    )
    box_bottom = HEIGHT - 176
    box_top = box_bottom - box_height if share_url else HEIGHT - MARGIN

    # 要点：在标题区与分享区之间均匀铺开，避免底部留一大块空白
    bullet_font = _font(False, 34)
    bullet_blocks = [
        _limit_lines(draw, text, bullet_font, CONTENT_WIDTH - 44, 2)
        for text in lines[:5]
    ]
    natural = sum(46 * len(block) + 30 for block in bullet_blocks)
    room = box_top - 32 - y
    gap = 30
    if bullet_blocks and natural < room:
        gap += min(46.0, (room - natural) / len(bullet_blocks))
    for block in bullet_blocks:
        if y + 34 > box_top - 30:
            break
        draw.ellipse((MARGIN + 6, y + 18, MARGIN + 18, y + 30), fill=ACCENT)
        for offset, line in enumerate(block):
            draw.text((MARGIN + 44, y + offset * 46), line,
                      font=bullet_font, fill=(214, 224, 240))
        y += 46 * len(block) + gap

    if not share_url:
        return image

    # 分享区
    draw.rounded_rectangle(
        (MARGIN, box_top, WIDTH - MARGIN, box_bottom),
        radius=32,
        fill=BOX_BG,
    )
    inner_x = MARGIN + 48
    inner_y = box_top + box_pad
    draw.text((inner_x, inner_y), "分享链接", font=label_font, fill=BOX_LABEL)
    inner_y += 32 + 14
    for line in url_lines or ["（分享链接待补充）"]:
        draw.text((inner_x, inner_y), line, font=url_font, fill=BOX_INK)
        inner_y += url_lh
    inner_y += 6
    draw.line((inner_x, inner_y, WIDTH - MARGIN - 48, inner_y), fill=RULE, width=2)
    inner_y += 12
    code_text = f"提取码  {share_code}" if share_code else "无需提取码"
    draw.text((inner_x, inner_y), code_text, font=code_font, fill=BOX_CODE)

    # 底部操作提示
    steps = "打开夸克网盘 → 粘贴链接 → 立即保存"
    draw.text((WIDTH // 2, HEIGHT - 92), steps, font=_font(False, 32),
              fill=MUTED, anchor="mm")
    return image


def _background() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG_TOP)
    draw = ImageDraw.Draw(image)
    span = HEIGHT - 1
    for y in range(HEIGHT):
        ratio = y / span
        color = tuple(
            round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * ratio) for i in range(3)
        )
        draw.line((0, y, WIDTH, y), fill=color)

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse(
        (WIDTH - 420, -260, WIDTH + 240, 400), fill=(56, 130, 246, 26)
    )
    ImageDraw.Draw(glow).ellipse(
        (-260, HEIGHT - 520, 320, HEIGHT + 60), fill=(56, 189, 248, 16)
    )
    return Image.alpha_composite(image.convert("RGBA"), glow).convert("RGB")


# ================================================================ 字体与排版


@lru_cache(maxsize=64)
def _font(bold: bool, size: int) -> ImageFont.ImageFont:
    names = ("msyhbd.ttc", "simhei.ttf") if bold else ("msyh.ttc", "simhei.ttf")
    for name in names:
        try:
            font = ImageFont.truetype(str(_FONT_DIR / name), size)
            return font
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _measure(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> float:
    if not text:
        return 0.0
    left, _, right, _ = draw.textbbox((0, 0), text, font=font)
    return right - left


def _atoms(text: str) -> list[str]:
    """英文数字串整体不拆，中文与标点逐字，空格单独成原子。"""
    atoms: list[str] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            atoms.append("".join(buffer))
            buffer.clear()

    for char in text:
        if char.isspace():
            flush()
            atoms.append(" ")
        elif char.isascii() and char.isalnum():
            buffer.append(char)
        else:
            flush()
            atoms.append(char)
    flush()
    return atoms


def _wrap(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    lines: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current.strip():
            lines.append(current.rstrip())
        current = ""

    for atom in _atoms(text):
        if atom == " ":
            if current and _measure(draw, current + " ", font) <= max_width:
                current += " "
            continue
        if _measure(draw, current + atom, font) <= max_width:
            current += atom
            continue
        if _measure(draw, atom, font) <= max_width:
            flush()
            current = atom
            continue
        # 单个原子就超宽（例如长链接），逐字符拆开
        for char in atom:
            candidate = current + char
            if current and _measure(draw, candidate, font) > max_width:
                flush()
                current = char
            else:
                current = candidate
    flush()
    return lines or [""]


def _limit_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    lines = _wrap(draw, text, font, max_width)
    if len(lines) <= max_lines:
        return lines
    kept = lines[:max_lines]
    kept[-1] = _ellipsize(draw, kept[-1], font, max_width)
    return kept


def _ellipsize(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
) -> str:
    suffix = "…"
    candidate = text.rstrip("…")
    while candidate and _measure(draw, candidate + suffix, font) > max_width:
        candidate = candidate[:-1]
    return candidate.rstrip() + suffix


def _fit_title(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_lines: int,
) -> tuple[ImageFont.ImageFont, list[str]]:
    for size in (72, 66, 60, 54, 48):
        font = _font(True, size)
        lines = _wrap(draw, text, font, max_width)
        if len(lines) <= max_lines:
            return font, lines
    font = _font(True, 48)
    return font, _limit_lines(draw, text, font, max_width, max_lines)


# ================================================================ 路径


def _target_path(path) -> Path:
    """文件名只保留已知字符，扩展名统一为 .png。"""
    candidate = Path(path)
    stem = candidate.stem or candidate.name or "card"
    return candidate.with_name(f"{_safe(stem)}.png")


def _safe(stem: str) -> str:
    if _SAFE_NAME_RE.match(stem):
        return stem
    cleaned = _SAFE_CHAR_RE.sub("_", stem).strip("._")[:48]
    return cleaned or "card"
