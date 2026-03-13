#!/usr/bin/env python3
"""
PDF Content Extractor - 从编号标题式 PDF 中提取标题、文本和图片。

功能：
1. 识别编号标题（如 "1. 姓和氏有区别"），支持双栏混排
2. 按标题分段提取文本内容，标题前内容归入 "00_前言"
3. 提取图片并按阅读顺序归属到对应标题
4. 图片等比缩放至目标尺寸（默认 1170×1236），白底填充居中
5. 按标题创建文件夹保存，输出 report.json（含失败图片记录）
6. 支持按印刷页码指定处理范围（自动扫描页面底部页码）
7. 支持传入 PDF 目录，批量处理所有 .pdf 文件

跨平台支持：macOS / Linux / Windows

用法：
    python pdf_extractor.py <pdf_path_or_dir> [--pages "1-5,10"] [--output-dir <dir>] [--width 1170] [--height 1236]

依赖：
    pip install PyMuPDF Pillow
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from io import BytesIO
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF
from PIL import Image


# --- 常量 ---
DEFAULT_TARGET_WIDTH = 1170
DEFAULT_TARGET_HEIGHT = 1236
DEFAULT_INNER_WIDTH = 1043   # 图片内容区域宽度
DEFAULT_INNER_HEIGHT = 1032  # 图片内容区域高度
MIN_IMAGE_SIZE = 50  # 过滤装饰性小图（像素）
TITLE_FONT_SIZE_THRESHOLD = 20.0  # 编号标题字号阈值
TITLE_PATTERN = re.compile(r'^(\d+)[\.\．]\s*(.+)')
FOOTER_HEADER_SIZE_THRESHOLD = 9.5  # 低于此字号视为页眉页脚
COLUMN_SPLIT_RATIO = 0.5  # 页面宽度中点比例，用于区分左右栏

# 印刷页码正则（页面底部）
# 奇数页: "第X篇：...｜     N"
PRINTED_PAGE_ODD = re.compile(r'[｜|]\s*(\d+)\s*$')
# 偶数页: "N      ｜ 书名"
PRINTED_PAGE_EVEN = re.compile(r'^\s*(\d+)\s*[｜|]')
FOOTER_Y_RATIO = 0.90  # 页面高度 90% 以下视为底部区域
FOOTER_FONT_MAX = 10.0  # 底部页码字号上限


def _scan_printed_pages(doc: fitz.Document) -> dict[int, int]:
    """扫描所有页面底部，提取印刷页码与物理页码的映射。

    印刷页码位于页面底部（y > 90% page_height），字号 < 10pt。
    奇数页格式: "第X篇：...｜ N"
    偶数页格式: "N ｜ 书名"

    Returns:
        dict: {印刷页码: 物理页码}
    """
    mapping: dict[int, int] = {}

    for page_num in range(len(doc)):
        page = doc[page_num]
        page_height = page.rect.height
        y_threshold = page_height * FOOTER_Y_RATIO
        page_dict = page.get_text("dict")

        for block in page_dict["blocks"]:
            if "lines" not in block:
                continue
            for line in block["lines"]:
                spans = line["spans"]
                if not spans:
                    continue

                # 仅检查底部区域、小字号
                bbox_y = line["bbox"][1]
                max_size = max(s["size"] for s in spans)
                if bbox_y < y_threshold or max_size >= FOOTER_FONT_MAX:
                    continue

                text = "".join(s["text"] for s in spans).strip()
                if not text:
                    continue

                # 尝试两种正则匹配
                match = PRINTED_PAGE_ODD.search(text)
                if not match:
                    match = PRINTED_PAGE_EVEN.match(text)

                if match:
                    printed_num = int(match.group(1))
                    if printed_num not in mapping:
                        mapping[printed_num] = page_num

    return mapping


def parse_pages(pages_str: str) -> set[int]:
    """解析用户输入的页码字符串。

    支持格式: "1-5", "3", "1-3,7,10-15"

    Returns:
        set[int]: 印刷页码集合
    """
    result: set[int] = set()
    for part in pages_str.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_str, end_str = part.split("-", 1)
            start, end = int(start_str.strip()), int(end_str.strip())
            result.update(range(start, end + 1))
        else:
            result.add(int(part))
    return result


def _reading_order_key(page_num: int, bbox: tuple, page_width: float) -> tuple:
    """计算阅读顺序排序键：(页码, 栏序, y坐标)。

    双栏排版中，左栏内容优先于右栏。
    栏判断基于文本块的 x 中心位置。
    """
    x_center = (bbox[0] + bbox[2]) / 2
    column = 0 if x_center < page_width * COLUMN_SPLIT_RATIO else 1
    return (page_num, column, bbox[1])


def _build_ordered_elements(
    doc: fitz.Document,
    physical_pages: set[int] | None = None,
) -> list[dict]:
    """构建全局阅读顺序的元素列表（文本行 + 图片）。

    每个元素包含 type, page, order_key 及类型相关数据。

    Args:
        doc: PyMuPDF 文档对象
        physical_pages: 要处理的物理页码集合，None 表示全部处理
    """
    elements = []

    for page_num in range(len(doc)):
        if physical_pages is not None and page_num not in physical_pages:
            continue
        page = doc[page_num]
        page_width = page.rect.width
        page_dict = page.get_text("dict")

        # 文本行
        for block in page_dict["blocks"]:
            if "lines" not in block:
                continue
            for line in block["lines"]:
                spans = line["spans"]
                if not spans:
                    continue

                max_size = max(s["size"] for s in spans)
                text = "".join(s["text"] for s in spans).strip()
                if not text or max_size < FOOTER_HEADER_SIZE_THRESHOLD:
                    continue

                order_key = _reading_order_key(page_num, line["bbox"], page_width)

                # 检查是否为编号标题
                is_title = False
                title_match = None
                if max_size >= TITLE_FONT_SIZE_THRESHOLD:
                    title_match = TITLE_PATTERN.match(text)
                    if title_match:
                        is_title = True

                elements.append({
                    "type": "title" if is_title else "text",
                    "page": page_num,
                    "bbox": line["bbox"],
                    "order_key": order_key,
                    "text": text,
                    "font_size": max_size,
                    "title_number": int(title_match.group(1)) if title_match else None,
                    "title_text": title_match.group(2).strip() if title_match else None,
                })

        # 图片
        seen_xrefs = set()
        for img_info in page.get_images():
            xref = img_info[0]
            smask_xref = img_info[1]  # SMask (软遮罩) xref，0 表示无遮罩
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)

            rects = page.get_image_rects(xref)
            for rect in rects:
                if rect.width < MIN_IMAGE_SIZE or rect.height < MIN_IMAGE_SIZE:
                    continue

                bbox = (rect.x0, rect.y0, rect.x1, rect.y1)
                order_key = _reading_order_key(page_num, bbox, page_width)

                elements.append({
                    "type": "image",
                    "page": page_num,
                    "bbox": bbox,
                    "order_key": order_key,
                    "xref": xref,
                    "smask_xref": smask_xref,
                    "rect": rect,
                })

    # 按阅读顺序排序
    elements.sort(key=lambda e: e["order_key"])
    return elements


def _assign_elements_to_sections(elements: list[dict]) -> list[dict]:
    """将全局有序元素分配到各标题段落。

    返回按标题编号排序的段落列表：
    [{number, title, texts: [str], images: [{xref, rect, page}]}]
    """
    sections = []
    current_section = None
    has_preamble = False

    for elem in elements:
        if elem["type"] == "title":
            # 开始新段落
            current_section = {
                "number": elem["title_number"],
                "title": elem["title_text"],
                "page": elem["page"],
                "y": elem["bbox"][1],
                "texts": [],
                "images": [],
            }
            sections.append(current_section)
        elif current_section is not None:
            if elem["type"] == "text":
                current_section["texts"].append(elem["text"])
            elif elem["type"] == "image":
                current_section["images"].append({
                    "xref": elem["xref"],
                    "smask_xref": elem.get("smask_xref", 0),
                    "rect": elem.get("rect"),
                    "page": elem["page"],
                })
        else:
            # 第一个标题之前的内容
            if not has_preamble:
                has_preamble = True
                current_section = {
                    "number": 0,
                    "title": "前言",
                    "page": elem["page"],
                    "y": elem.get("bbox", (0, 0, 0, 0))[1],
                    "texts": [],
                    "images": [],
                }
                sections.append(current_section)
            if elem["type"] == "text":
                current_section["texts"].append(elem["text"])
            elif elem["type"] == "image":
                current_section["images"].append({
                    "xref": elem["xref"],
                    "smask_xref": elem.get("smask_xref", 0),
                    "rect": elem["rect"],
                    "page": elem["page"],
                })

    # 按编号排序（处理可能的乱序）
    sections.sort(key=lambda s: s["number"])
    return sections


def _extract_and_compose_image(
    doc: fitz.Document,
    xref: int,
    smask_xref: int = 0,
) -> Image.Image:
    """从 PDF 提取图片，处理 CMYK 色彩空间和 SMask 遮罩。

    对于 CMYK 图片：先转 RGB，再应用 SMask 遮罩，最后合成到白底。
    对于其他色彩空间：直接转 RGB。

    Args:
        doc: PyMuPDF 文档对象
        xref: 图片 xref 引用
        smask_xref: SMask（软遮罩）xref，0 表示无遮罩

    Returns:
        合成后的 RGB PIL Image 对象
    """
    img_data = doc.extract_image(xref)
    if not img_data or not img_data["image"]:
        raise ValueError(f"无法提取图片 xref={xref}")

    img = Image.open(BytesIO(img_data["image"]))

    # CMYK→RGB 转换
    if img.mode == "CMYK":
        img_rgb = img.convert("RGB")
    elif img.mode != "RGB":
        img_rgb = img.convert("RGB")
    else:
        img_rgb = img

    # 应用 SMask（软遮罩）作为 Alpha 通道
    if smask_xref > 0:
        try:
            smask_data = doc.extract_image(smask_xref)
            if smask_data and smask_data["image"]:
                smask = Image.open(BytesIO(smask_data["image"])).convert("L")
                # 确保 SMask 尺寸与图片一致
                if smask.size != img_rgb.size:
                    smask = smask.resize(img_rgb.size, Image.LANCZOS)
                # 合成：RGB + Alpha → 白底 RGB
                img_rgba = img_rgb.copy()
                img_rgba.putalpha(smask)
                white_bg = Image.new("RGB", img_rgba.size, (255, 255, 255))
                white_bg.paste(img_rgba, mask=img_rgba.split()[3])
                return white_bg
        except Exception as e:
            print(f"  [警告] 应用 SMask xref={smask_xref} 失败，使用无遮罩图片: {e}",
                  file=sys.stderr)

    return img_rgb


def resize_image_to_target(
    img: Image.Image,
    target_width: int = DEFAULT_TARGET_WIDTH,
    target_height: int = DEFAULT_TARGET_HEIGHT,
    inner_width: int = DEFAULT_INNER_WIDTH,
    inner_height: int = DEFAULT_INNER_HEIGHT,
) -> Image.Image:
    """等比缩放图片至内容区域尺寸内，白底画布居中放置。

    外框尺寸为 target_width × target_height（如 1170×1236），
    图片内容等比缩放到 inner_width × inner_height（如 1043×1032）范围内，
    四周留白作为内边距。

    Args:
        img: PIL Image 对象（RGB 模式）
        target_width: 画布总宽度（像素），默认 1170
        target_height: 画布总高度（像素），默认 1236
        inner_width: 图片内容区域宽度（像素），默认 1043
        inner_height: 图片内容区域高度（像素），默认 1032

    Returns:
        处理后的 PIL Image 对象
    """
    # 等比缩放至内容区域
    orig_w, orig_h = img.size
    scale = min(inner_width / orig_w, inner_height / orig_h)
    new_w = int(orig_w * scale)
    new_h = int(orig_h * scale)
    img_resized = img.resize((new_w, new_h), Image.LANCZOS)

    # 白底画布，居中粘贴
    canvas = Image.new("RGB", (target_width, target_height), (255, 255, 255))
    offset_x = (target_width - new_w) // 2
    offset_y = (target_height - new_h) // 2
    canvas.paste(img_resized, (offset_x, offset_y))

    return canvas


def save_image(
    doc: fitz.Document,
    xref: int,
    smask_xref: int,
    output_path: Path,
    target_width: int = DEFAULT_TARGET_WIDTH,
    target_height: int = DEFAULT_TARGET_HEIGHT,
) -> bool:
    """从 PDF 提取图片并保存为目标尺寸的 PNG。

    处理 CMYK 色彩空间转换和 SMask 遮罩合成，确保输出与 PDF 渲染一致。

    Returns:
        True 成功，False 失败
    """
    try:
        img = _extract_and_compose_image(doc, xref, smask_xref)
        canvas = resize_image_to_target(img, target_width, target_height)
        canvas.save(str(output_path), "PNG")
        return True
    except Exception as e:
        print(f"  [警告] 提取图片 xref={xref} 失败: {e}", file=sys.stderr)
        return False


def sanitize_dirname(name: str, max_length: int = 50) -> str:
    """清理文件夹名，去除不安全字符并限制长度。"""
    name = re.sub(r'[<>:"/\\|?*]', '', name)
    name = name.strip('. ')
    if len(name) > max_length:
        name = name[:max_length].rstrip()
    return name


def process_pdf(
    pdf_path: str,
    output_dir: str | None = None,
    pages: str | None = None,
    target_width: int = DEFAULT_TARGET_WIDTH,
    target_height: int = DEFAULT_TARGET_HEIGHT,
) -> dict:
    """主处理函数。

    Args:
        pdf_path: PDF 文件路径
        output_dir: 输出目录，默认为 PDF 同目录下的 output/
        pages: 印刷页码范围，如 "1-5,10"。None 时自动处理所有有印刷页码的页面
        target_width: 图片目标宽度（像素），默认 1170
        target_height: 图片目标高度（像素），默认 1236

    Returns:
        处理报告 dict
    """
    pdf_path = Path(pdf_path).resolve()
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF 文件不存在: {pdf_path}")

    out_root = Path(output_dir).resolve() if output_dir else pdf_path.parent / "output"

    with fitz.open(str(pdf_path)) as doc:
        # 扫描印刷页码映射
        printed_map = _scan_printed_pages(doc)

        if printed_map:
            print(f"印刷页码映射: 共 {len(printed_map)} 页 "
                  f"(印刷页 {min(printed_map)}-{max(printed_map)}, "
                  f"物理页 {min(printed_map.values())}-{max(printed_map.values())})")
        else:
            print("未检测到印刷页码，将处理所有页面")

        # 确定要处理的物理页码
        physical_pages: set[int] | None = None
        printed_range_info = "全部页面"

        if pages is not None:
            # 用户指定了印刷页码
            requested_printed = parse_pages(pages)
            physical_pages = set()
            missing_pages = []
            for p in sorted(requested_printed):
                if p in printed_map:
                    physical_pages.add(printed_map[p])
                else:
                    missing_pages.append(p)
            if missing_pages:
                print(f"  [警告] 以下印刷页码未找到: {missing_pages}", file=sys.stderr)
            printed_range_info = f"指定印刷页码: {pages}"
        elif printed_map:
            # 未指定页码，自动使用所有有印刷页码的页面
            physical_pages = set(printed_map.values())
            printed_range_info = f"自动检测: 印刷页 {min(printed_map)}-{max(printed_map)}"

        report = {
            "pdf": str(pdf_path),
            "pages": len(doc),
            "printed_page_range": printed_range_info,
            "physical_pages_processed": sorted(physical_pages) if physical_pages else list(range(len(doc))),
            "output_dir": str(out_root),
            "sections": [],
        }

        # Step 1: 构建全局阅读顺序元素列表
        elements = _build_ordered_elements(doc, physical_pages)

        # Step 2: 按标题分段
        sections = _assign_elements_to_sections(elements)

        print(f"识别到 {len(sections)} 个标题:")
        for s in sections:
            print(f"  [{s['number']:02d}] {s['title']} (page={s['page']}, y={s['y']:.0f})")

        if not sections:
            print("[错误] 未识别到编号标题，请检查 PDF 格式。", file=sys.stderr)
            return report

        # Step 3: 逐段输出
        total_images = 0

        for section in sections:
            dir_name = f"{section['number']:02d}_{sanitize_dirname(section['title'])}"
            section_dir = out_root / dir_name
            images_dir = section_dir / "images"
            images_dir.mkdir(parents=True, exist_ok=True)

            # 保存文本
            text = "\n".join(section["texts"])
            content_path = section_dir / "content.txt"
            content_path.write_text(text, encoding="utf-8")

            # 保存图片
            saved_count = 0
            failed_images = []
            for j, img in enumerate(section["images"]):
                img_path = images_dir / f"{j + 1:02d}.png"
                if save_image(doc, img["xref"], img.get("smask_xref", 0), img_path, target_width, target_height):
                    saved_count += 1
                else:
                    failed_images.append({"index": j + 1, "xref": img["xref"]})

            total_images += saved_count

            section_info = {
                "number": section["number"],
                "title": section["title"],
                "dir": dir_name,
                "text_length": len(text),
                "image_count": saved_count,
                "failed_images": failed_images,
            }
            report["sections"].append(section_info)
            status = "OK" if not failed_images else "WARN"
            print(f"  [{status}] {dir_name}: {len(text)} chars, {saved_count} images")

    report["total_titles"] = len(sections)
    report["total_images"] = total_images

    # 保存报告
    report_path = out_root / "report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"\n处理完成:")
    print(f"  标题数: {len(sections)}")
    print(f"  图片数: {total_images}")
    print(f"  输出目录: {out_root}")

    return report


def _collect_pdf_files(input_path: Path) -> list[Path]:
    """收集要处理的 PDF 文件列表。

    Args:
        input_path: PDF 文件路径或包含 PDF 的目录路径

    Returns:
        PDF 文件路径列表
    """
    if input_path.is_dir():
        pdf_files = sorted(input_path.glob("*.pdf"))
        if not pdf_files:
            raise FileNotFoundError(f"目录中未找到 PDF 文件: {input_path}")
        return pdf_files
    elif input_path.is_file():
        return [input_path]
    else:
        raise FileNotFoundError(f"路径不存在: {input_path}")


def main():
    parser = argparse.ArgumentParser(description="PDF 内容提取与整理工具")
    parser.add_argument("pdf_path", help="PDF 文件路径或目录路径（目录时处理所有 .pdf 文件）")
    parser.add_argument("--output-dir", "-o", help="输出目录（默认: PDF同目录/output/）")
    parser.add_argument(
        "--pages", "-p",
        help="印刷页码范围，如 '1-5,10'（不指定则自动处理所有有印刷页码的页面）",
    )
    parser.add_argument(
        "--width", type=int, default=DEFAULT_TARGET_WIDTH,
        help=f"图片目标宽度（默认: {DEFAULT_TARGET_WIDTH}）",
    )
    parser.add_argument(
        "--height", type=int, default=DEFAULT_TARGET_HEIGHT,
        help=f"图片目标高度（默认: {DEFAULT_TARGET_HEIGHT}）",
    )
    args = parser.parse_args()

    try:
        input_path = Path(args.pdf_path).resolve()
        pdf_files = _collect_pdf_files(input_path)

        all_reports = []
        for pdf_file in pdf_files:
            if len(pdf_files) > 1:
                print(f"\n{'='*60}")
                print(f"处理: {pdf_file.name}")
                print(f"{'='*60}")

            report = process_pdf(
                str(pdf_file), args.output_dir, args.pages,
                args.width, args.height,
            )
            all_reports.append(report)

        # 输出 JSON 报告到 stdout（供 skill 解析）
        print("\n--- REPORT_JSON ---")
        if len(all_reports) == 1:
            print(json.dumps(all_reports[0], ensure_ascii=False, indent=2))
        else:
            print(json.dumps(all_reports, ensure_ascii=False, indent=2))
    except Exception as e:
        print(f"[错误] {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    # Windows 终端 UTF-8 输出支持
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    main()
