# ScholarSkill Configuration Guide

**Version**: v1.0.0  
**Last Updated**: 2026-03-18

---

## Configuration Flow Overview

Before you begin, decide whether you want the `zh-CN/` package or the `en/` package. Each language package has its own `configure.py`, and each one syncs templates into a language-specific template subdirectory.

```text
1. Run the setup script (auto / semi / manual)
   ↓
2. Provide or detect the Obsidian vault
   ↓
3. Create the folder structure
   ↓
4. Sync templates into the language-specific template folder
   ↓
5. Check dependency skills
   ↓
6. Generate the config file
   ↓
7. Start using ScholarSkill
```

---

## Setup Modes in Detail

### Mode 1: Fully Automatic Setup (`auto`)

**Use when**
- you are using ScholarSkill for the first time
- Obsidian is already installed in a common place
- you do not want to configure things by hand

**Command**
```bash
cd ~/.openclaw/workspace-scholar/skills/scholar-skill
python en/scripts/configure.py auto --vault-path "/your/Obsidian/Vault"
```

**What it does**
1. uses the Obsidian vault path you pass in (or scans common paths only if you do not pass one)
2. creates the folder structure (`0-Inbox`, `1-Papers`, `2-Knowledge`, `3-MOCs`, `4-Outputs`, `9-Templates`, `memory`)
3. syncs the English templates into `9-Templates/en/`
4. checks dependency skills
5. generates the config file

**Auto-detected paths**
- `~/ObsidianVault`
- `~/Documents/ObsidianVault`
- `~/obsidian-vault`
- `~/knowledge-base`
- `~/second-brain`
- and subdirectories inside those locations

**If `--vault-path` is not provided and detection fails**
```text
✗ No Obsidian vault was detected automatically
ℹ Auto mode requires an existing Obsidian vault
ℹ Please use semi or manual mode:
  python en/scripts/configure.py semi --vault-path "/your/Obsidian/Vault"
```

At that point, switch to semi-automatic mode.

---

### Mode 2: Semi-Automatic Setup (`semi`) - Recommended

**Use when**
- you want to confirm each operation
- Obsidian is in a non-standard location
- you want to customize some of the setup

**Command**
```bash
python en/scripts/configure.py semi --vault-path "/your/Obsidian/Vault"
```

**Interactive flow**

```text
=============================================================
                 ScholarSkill Setup Wizard
=============================================================

INFO Mode: semi
INFO Detecting Obsidian vault...
WARN No vault detected automatically
Enter Obsidian vault path: /Users/username/my-vault

INFO Path verified: /Users/username/my-vault exists
Create the Obsidian folder structure? (y/n): y

INFO Creating directories...
OK Created: 1-Papers/By-Topic
OK Created: 2-Knowledge/Concepts
...

INFO Checking dependency skills...
OK arxiv-watcher installed
WARN academic-research-hub missing

Install academic-research-hub now? (y/n): y
INFO Installing academic-research-hub...
WARN Please install manually: clawhub install academic-research-hub

OK Config written: ~/.openclaw/workspace-scholar/config/scholar.yml
OK Templates synced: 9-Templates/en/
```

---

### Mode 3: Manual Setup (`manual`)

**Use when**
- you are an advanced user
- you know exactly what you want
- you want full control over the process

**Command**
```bash
python en/scripts/configure.py manual --vault-path "/your/Obsidian/Vault"
```

**Flow**
1. enter the Obsidian path manually
2. skip directory creation for now
3. only check dependencies without installation prompts
4. generate a minimal config file

---

## Config File

After setup, the config file is located at:

```text
~/.openclaw/workspace-scholar/config/scholar.yml
```

If that directory does not exist, it falls back to:

```text
~/.openclaw/workspace/config/scholar.yml
```

### Key Fields

#### 1. Obsidian Path (Required)
```yaml
obsidian:
  vault_path: /Users/your-username/ObsidianVault  # required
```

**Recommended practice**  
Pass `--vault-path` on the first run so the script never points at the wrong vault.

**How to find your Obsidian path**
1. Open Obsidian
2. Click "Open another vault" in the lower-left corner
3. Right-click the current vault and choose "Copy path"
4. Paste it into the config file if needed

#### 2. Reading Level (Optional)
```yaml
reading:
  default_level: L2  # L1 (quick) / L2 (standard) / L3 (deep)
```

#### 3. Notifications (Optional)
```yaml
notification:
  feishu_enabled: false
  feishu_user_id: ""
```

#### 4. Priority Keywords (Recommended to customize)
```yaml
priority:
  p0_keywords:
    - "CAD Generation"
    - "Physical AI"
    - "World Model"

  p1_keywords:
    - "LLM Agent"
    - "Reasoning"
    - "3D Generation"

  p2_keywords:
    - "Other topics"
```

**Suggestion**: adapt these keywords to your actual research direction.

#### 5. Reflection and Confirmation (Recommended to keep defaults)
```yaml
reflection:
  enable_reflection: true
  l1_after_each_paper: true
  l2_schedule: weekly
  l3_schedule: monthly

confirmation:
  enable_human_confirmation: true
  trigger_on_new_moc: true
  trigger_on_core_paper: true
  trigger_on_cognitive_conflict: true
```

**Meaning**
- `reflection` controls single-paper, weekly, and monthly reflection cadence
- `confirmation` controls when key items are sent into `0-Inbox/` for human confirmation

---

## Dependency Skills

### Required Dependencies

| Skill | Purpose | Install Command |
|------|------|---------|
| `obsidian-direct` | Obsidian file operations | `clawhub install obsidian-direct` |
| `arxiv-watcher` | ArXiv paper search | `clawhub install arxiv-watcher` |

### Recommended Dependencies

| Skill | Purpose | Install Command |
|------|------|---------|
| `academic-research-hub` | multi-source academic search | `clawhub install academic-research-hub` |
| `tavily` | web extraction | `clawhub install tavily` |
| `pdf` | PDF text extraction | `clawhub install pdf` |

### Check Dependencies

```bash
# List installed skills
clawhub list

# Or verify with OpenClaw (read-only commands)
openclaw skills list
openclaw skills check <skill-name>

# Or inspect manually
ls ~/.openclaw/workspace-scholar/skills/
```

---

## Directory Structure

The setup script creates the following folders inside the Obsidian vault:

```text
ObsidianVault/
├── 0-Inbox/                  # confirmation requests and pending decisions
├── 1-Papers/                 # paper notes
│   ├── By-Topic/
│   ├── By-Year/
│   └── To-Process/
├── 2-Knowledge/              # atomic knowledge
│   ├── Concepts/
│   ├── Insights/
│   ├── Methods/
│   ├── Questions/
│   └── People/
├── 3-MOCs/                   # knowledge maps
├── 4-Applications/           # applied knowledge outputs
├── 4-Surveys/                # survey and review work
├── 4-Outputs/
│   ├── Reflections/
│   │   ├── L1/
│   │   ├── L2/
│   │   └── L3/
│   ├── Confirmation-Records/
│   ├── Drafts/
│   └── Literature-Reviews/
├── 9-Templates/
│   └── en/                   # English template pack
└── memory/
    ├── semantic/
    ├── episodic/
    └── inbox/
```

**Manual creation** (if automatic creation fails):
```bash
cd /your/obsidian/vault
mkdir -p 0-Inbox
mkdir -p 1-Papers/By-Topic
mkdir -p 1-Papers/By-Year
mkdir -p 1-Papers/To-Process
mkdir -p 2-Knowledge/Concepts
mkdir -p 2-Knowledge/Insights
mkdir -p 2-Knowledge/Methods
mkdir -p 2-Knowledge/Questions
mkdir -p 2-Knowledge/People
mkdir -p 3-MOCs
mkdir -p 4-Outputs/Reflections/L1
mkdir -p 4-Outputs/Reflections/L2
mkdir -p 4-Outputs/Reflections/L3
mkdir -p 4-Outputs/Confirmation-Records
mkdir -p 9-Templates/en
mkdir -p memory/semantic
mkdir -p memory/episodic
mkdir -p memory/inbox
```

### Template Sync

The setup script syncs the packaged templates into `9-Templates/en/`, including:

- `Template-Paper-Note-L2.md`
- `Template-Paper-Note-L3.md`
- `Template-Reflection-L1.md`
- `Template-Reflection-L2.md`
- `Template-Reflection-L3.md`
- `Template-Confirmation-Request.md`
- `Template-Concept.md`
- `Template-Insight.md`
- `Template-Method.md`
- `Template-Question.md`
- `Template-Person.md`
- `Template-MOC.md`
- `Procedure-Human-Confirmation.md`

That means users can directly browse and reference the templates inside the Obsidian vault after setup.

---

## Troubleshooting

### Problem 1: Setup script cannot run

**Error**: `Permission denied`

**Fix**
```bash
chmod +x en/scripts/configure.py
python en/scripts/configure.py auto --vault-path "/your/Obsidian/Vault"
```

---

### Problem 2: Obsidian vault cannot be found

**Error**: `No Obsidian vault detected automatically`

**Fix**
1. use semi mode: `python en/scripts/configure.py semi --vault-path "/your/Obsidian/Vault"`
2. provide the full path manually
3. if the path does not exist yet, create it first with `mkdir -p /path/to/vault`

---

### Problem 3: Dependency skill installation fails

**Error**: `skill not found`

**Fix**
```bash
# Install with ClawHub
clawhub install <skill-name>

# If ClawHub is unavailable, clone the skill manually from GitHub
```

---

### Problem 4: Config file generation fails

**Error**: `cannot write config file`

**Fix**
```bash
# Check directory permissions
ls -la ~/.openclaw/workspace/

# Create the directory if needed
mkdir -p ~/.openclaw/workspace-scholar/config

# Rerun setup
python en/scripts/configure.py manual --vault-path "/your/Obsidian/Vault"
```

---

### Problem 5: Want to reconfigure

**Fix**
```bash
# Remove the config file
rm ~/.openclaw/workspace-scholar/config/scholar.yml

# Run setup again
python en/scripts/configure.py auto --vault-path "/your/Obsidian/Vault"
```

---

## Verify the Setup

After setup, run the following commands:

```bash
# 1. Check that the config file exists
cat ~/.openclaw/workspace-scholar/config/scholar.yml

# 2. Check the Obsidian directory structure
ls -la /your/obsidian/vault/1-Papers/
ls -la /your/obsidian/vault/memory/

# 3. Check dependency skills
clawhub list | grep -E "arxiv|obsidian|academic"

# 4. Optional smoke test
openclaw scholar read --help
```

---

## Need Help?

If you hit other issues:

1. inspect the log: `cat ~/.openclaw/workspace/logs/scholar.log`
2. open an issue: [https://github.com/EESJGong/scholar-skill/issues](https://github.com/EESJGong/scholar-skill/issues)
3. browse the docs: [https://github.com/EESJGong/scholar-skill/tree/main/docs](https://github.com/EESJGong/scholar-skill/tree/main/docs)

---

Enjoy using ScholarSkill.
