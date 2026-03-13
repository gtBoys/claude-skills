---
name: pdf-content-extractor
description: |
  从编号标题式 PDF 中提取内容、图片并按标题整理到独立文件夹。
  支持双栏混排、印刷页码映射、图片等比缩放白底填充，AI 精简文本。
  Extract structured content and images from numbered-title PDFs into organized folders.
argument-hint: "<pdf_path_or_dir> [--pages \"1-5,10\"] [--output-dir <dir>] [--width 1170] [--height 1236]"
allowed-tools:
  - Bash
  - Read
  - Write
---

# PDF 内容提取与整理

## 触发条件

当用户要求从 PDF 中提取内容、图片并按标题整理时使用此 skill。
典型触发语：
- "提取 PDF 内容"
- "把 PDF 按标题拆分"
- "提取 PDF 中的图片和文字"

## 前置要求

运行前确认依赖已安装（仅首次需要）：

```bash
pip install -r "$SKILL_DIR/requirements.txt"
```

如果 `pip` 报错，尝试 `pip3`。

所需依赖：
- Python 3.10+
- PyMuPDF (`fitz`)：PDF 解析和图片提取
- Pillow (`PIL`)：图片尺寸调整

## 参数

- `pdf_path`（必需）：PDF 文件的绝对路径，或包含 PDF 文件的目录路径（目录时处理所有 `.pdf` 文件）
- `--pages`（可选）：印刷页码范围，如 `"1-5,10"`。不指定时自动处理所有有印刷页码的页面（跳过封面、目录等无页码页面）
- `--output-dir`（可选）：输出目录，默认为 PDF 同目录下的 `output/`
- `--width`（可选）：图片目标宽度，默认 1170
- `--height`（可选）：图片目标高度，默认 1236

## 工作流

### Step 1：运行提取脚本

执行核心 Python 脚本进行结构化提取：

```bash
python3 "$SKILL_DIR/scripts/pdf_extractor.py" "<pdf_path_or_dir>" [--pages "1-5,10"] [--output-dir "<output_dir>"] [--width 1170] [--height 1236]
```

> **Windows 用户**：将 `python3` 替换为 `python`。

脚本功能：
- 自动扫描页面底部印刷页码，建立印刷页码→物理页码映射
- 支持按印刷页码指定处理范围（`--pages "1-5,10"`）
- 不指定页码时自动跳过封面、目录等无印刷页码的页面
- 支持传入目录路径，批量处理目录下所有 `.pdf` 文件
- 识别编号标题（如 "1. 标题名"），使用字号阈值 + 正则双重判断
- 按阅读顺序（左栏优先、从上到下）分段提取文本和图片
- 标题前的内容自动归入 "00_前言" 段落
- 图片等比缩放至目标尺寸（默认 1170×1236），白底填充居中，输出 PNG
- 过滤装饰性小图（< 50×50 像素）
- report.json 中记录失败图片详情及印刷页码处理范围

输出结构：
```
output/
├── 00_前言/           # 标题前内容（如有）
│   ├── images/
│   └── content.txt
├── 01_标题名/
│   ├── images/
│   │   ├── 01.png
│   │   └── ...
│   └── content.txt    # 原始提取文本
├── 02_标题名/
│   └── ...
└── report.json        # 处理报告（含 failed_images）
```

### Step 2：AI 精简文本

脚本完成后，对每个 `content.txt` 进行 AI 精简：

1. 逐个读取 `content.txt`
2. 精简提炼内容：
   - 保留核心知识点和关键信息
   - 去除冗余表述和重复内容
   - 保持原文语气和专业术语
   - 目标：压缩至原文 30-50%
3. 将精简后的文本覆盖写入 `content.txt`

精简提示词模板：
```
请精简以下文本。要求：
- 保留核心观点和关键事实
- 去除重复和冗余表述
- 保持原文的知识性和准确性
- 压缩至原文的 30-50%

标题：{title}
原文：
{content}
```

### Step 3：输出报告

处理完成后，汇报：
- 识别到的标题总数
- 提取的图片总数（含失败数量）
- 精简前后的文本对比（可选）
- 输出目录路径

## 自动批准配置（可选）

为避免每次执行时手动确认，可在 `~/.claude/settings.json` 的 `permissions.allow` 中添加：

```json
"permissions": {
  "allow": [
    "Bash(python3 ~/.claude/skills/pdf-content-extractor/*)",
    "Bash(python ~/.claude/skills/pdf-content-extractor/*)",
    "Write(*/output/*/content.txt)"
  ]
}
```

## 设计说明

- **双栏支持**：使用阅读顺序算法（页码→栏序→y坐标）处理双栏混排
- **前言处理**：第一个编号标题之前的内容归入 "00_前言" 段落
- **图片质量**：使用 `get_images()` 提取原始嵌入图片，非截图
- **标题识别**：字体大小阈值 (≥20pt) + 编号正则 (`^\d+[.．]\s*.+`) 双重判断
- **图片尺寸**：等比缩放 + 白底填充，可通过 `--width`/`--height` 参数自定义
- **资源安全**：PDF 文件使用上下文管理器自动释放
- **错误追踪**：图片提取失败记录到 report.json 的 `failed_images` 字段
- **跨平台**：使用 `pathlib.Path` 处理路径，兼容 macOS / Linux / Windows
