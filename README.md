# Claude Skills Collection

A collection of custom skills for [Claude Code](https://docs.anthropic.com/en/docs/claude-code).

## Available Skills

| Skill | Description |
|-------|-------------|
| [pdf-content-extractor](skills/pdf-content-extractor/) | 从编号标题式 PDF 中提取内容、图片并按标题整理到独立文件夹 |

## Installation

### 1. Clone this repository

```bash
git clone https://github.com/gtBoys/claude-skills.git
```

### 2. Copy skill to Claude Code

```bash
# macOS / Linux
cp -r claude-skills/skills/<skill-name> ~/.claude/skills/

# Windows (PowerShell)
Copy-Item -Recurse claude-skills\skills\<skill-name> "$env:USERPROFILE\.claude\skills\"
```

### 3. Install dependencies

Check the skill's README for specific dependencies. For example:

```bash
pip install -r ~/.claude/skills/pdf-content-extractor/requirements.txt
```

## Update

```bash
cd claude-skills
git pull

# macOS / Linux
cp -r skills/<skill-name> ~/.claude/skills/

# Windows (PowerShell)
Copy-Item -Recurse -Force skills\<skill-name> "$env:USERPROFILE\.claude\skills\"
```

## License

MIT
