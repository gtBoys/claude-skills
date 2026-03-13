# pdf-content-extractor

A Claude Code skill that extracts structured content and images from numbered-title PDFs into organized folders.

从编号标题式 PDF 中提取内容、图片并按标题整理到独立文件夹。

## Features

- Automatic printed page number detection and mapping
- Dual-column layout support with reading order algorithm
- Numbered title recognition (font size threshold + regex)
- Image extraction with proportional scaling and white padding
- AI-powered text summarization (via Claude)
- Batch processing for directories containing multiple PDFs
- Cross-platform: macOS, Linux, Windows

## Prerequisites

- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) CLI installed
- Python 3.10+
- Dependencies: `PyMuPDF`, `Pillow`

## Installation

### 1. Copy skill to Claude Code skills directory

```bash
# macOS / Linux
mkdir -p ~/.claude/skills
cp -r pdf-content-extractor ~/.claude/skills/

# Windows (PowerShell)
New-Item -ItemType Directory -Force -Path "$env:USERPROFILE\.claude\skills"
Copy-Item -Recurse pdf-content-extractor "$env:USERPROFILE\.claude\skills\"
```

### 2. Install Python dependencies

```bash
pip install -r ~/.claude/skills/pdf-content-extractor/requirements.txt
```

### 3. (Optional) Configure auto-approve permissions

Add to `~/.claude/settings.json` under `permissions.allow` to skip manual confirmation:

```json
"permissions": {
  "allow": [
    "Bash(python3 ~/.claude/skills/pdf-content-extractor/*)",
    "Bash(python ~/.claude/skills/pdf-content-extractor/*)",
    "Write(*/output/*/content.txt)"
  ]
}
```

## Usage

In Claude Code, use the slash command:

```
/pdf-content-extractor
```

Then provide the PDF path and optional parameters:

```
/path/to/file.pdf --pages "1-5,10"
```

### Parameters

| Parameter | Required | Description | Default |
|-----------|----------|-------------|---------|
| `pdf_path` | Yes | PDF file or directory path | - |
| `--pages` | No | Printed page range (e.g. `"1-5,10"`) | All pages with printed numbers |
| `--output-dir` | No | Output directory | `<pdf_dir>/output/` |
| `--width` | No | Target image width (px) | 1170 |
| `--height` | No | Target image height (px) | 1236 |

### Output Structure

```
output/
├── 00_前言/           # Content before first title (if any)
│   ├── images/
│   └── content.txt
├── 01_Title/
│   ├── images/
│   │   ├── 01.png
│   │   └── ...
│   └── content.txt    # AI-summarized text
├── 02_Title/
│   └── ...
└── report.json        # Processing report
```

## Updating

Pull the latest version from the repository and overwrite the skill directory:

```bash
# macOS / Linux
cp -r pdf-content-extractor ~/.claude/skills/

# Windows (PowerShell)
Copy-Item -Recurse -Force pdf-content-extractor "$env:USERPROFILE\.claude\skills\"
```

## License

MIT
