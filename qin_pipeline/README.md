# The Qyr Interstellar Network (QIN) Pipeline

**An automated daily broadcast generator featuring Anchor-Unit 72**

The QIN Pipeline fetches real-world news, transforms it into a cynical alien "Entropy Stream" broadcast script, generates visual assets via ComfyUI, and exports TTS-ready dialogue for ChatterboxReader.

---

## Table of Contents

- [Features](#features)
- [Directory Structure](#directory-structure)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Pipeline Stages](#pipeline-stages)
- [Customizing Prompts](#customizing-prompts)
  - [LLM System Prompt (Qyr Translation)](#llm-system-prompt-qyr-translation)
  - [Image Generation Prompts](#image-generation-prompts)
- [Output Files](#output-files)
- [CLI Reference](#cli-reference)
- [Troubleshooting](#troubleshooting)

---

## Features

- **News Ingestion** — Fetches trending headlines from Google News and Reddit (r/science, r/technology, r/worldnews)
- **Qyr Translation Engine** — Transforms Earth news into alien broadcast terminology via Ollama LLM
- **Visual Generation** — Creates Subject Plates (Anchor-Unit 72) and Graphic Plates via ComfyUI
- **ChatterboxReader Export** — Outputs TTS-optimized scripts for high-quality voice synthesis
- **Fully Automated** — Single batch file runs the entire pipeline

---

## Directory Structure

```
qin_pipeline/
├── main.py                           # Pipeline orchestrator
├── run_qin.bat                       # Windows launcher with configuration
├── requirements.txt                  # Python dependencies
├── README.md                         # This file
│
├── config/
│   └── lore_almanac.json             # Terminology dictionary & Anchor-Unit 72 lore
│
├── modules/
│   ├── __init__.py
│   ├── news_fetcher.py               # RSS feed ingestion
│   ├── qyr_translator.py             # Ollama LLM integration
│   ├── visual_engineer.py            # ComfyUI prompt generation
│   ├── chatterbox_exporter.py        # TTS script formatting
│   ├── comfyui_client.py             # ComfyUI API client
│   └── comfyui_generator.py          # Image generation orchestrator
│
└── outputs/
    └── YYYY-MM-DD/                   # Daily output folders
        ├── broadcast_script.json     # Full script with scenes
        ├── comfyui_prompts.json      # All image prompts
        ├── anchor_dialogue_chatterbox.txt  # TTS-ready script
        ├── metadata.json             # Run metadata & stats
        └── images/                   # Generated images
            ├── INTRO_subject_plate.png
            ├── INTRO_graphic_plate.png
            ├── STORY_1_graphic_plate.png
            └── ...
```

---

## Installation

### Prerequisites

- Python 3.10+
- [Ollama](https://ollama.ai/) with `llama3.1` or `llama3.2` model
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) (optional, for image generation)
- [ChatterboxReader](../ChatterboxReader) (optional, for TTS)

### Setup

```bash
cd E:\AI\QIN\qin_pipeline

# Install dependencies
pip install -r requirements.txt

# Verify Ollama is running
curl http://localhost:11434/api/tags
```

---

## Quick Start

### Option 1: Batch File (Recommended)

Double-click `run_qin.bat` or run from terminal:

```batch
run_qin.bat
```

### Option 2: Command Line

```bash
python main.py --comfyui --graphic-plates-only
```

### Option 3: Minimal Run (Script Only)

```bash
python main.py --no-chatterbox
```

---

## Configuration

Edit the top of `run_qin.bat` to customize:

```batch
:: ---- Configuration ------------------------------------------------

set "OLLAMA_MODEL=llama3.1"              # Ollama model name
set "OLLAMA_URL=http://localhost:11434"  # Ollama API URL
set "MAX_HEADLINES=8"                    # Headlines to fetch

:: ChatterboxReader settings
set "CHATTERBOX_PATH=E:\AI\ChatterboxReader"

:: ComfyUI settings — set USE_COMFYUI=1 to generate images
set "USE_COMFYUI=1"
set "COMFYUI_URL=http://127.0.0.1:8188"
set "COMFYUI_CHECKPOINT=dreamshaperXL_v21TurboDPMSDE.safetensors"

:: Plate generation (only applies if USE_COMFYUI=1)
set "SUBJECT_PLATES_ONLY=0"              # 1 = Only anchor images
set "GRAPHIC_PLATES_ONLY=1"              # 1 = Only news graphics

:: Debug logging — set to 1 to enable
set "VERBOSE=0"
```

---

## Pipeline Stages

| Stage | Description | Output |
|-------|-------------|--------|
| 1. News Ingestion | Fetches RSS from Google News + Reddit | `NewsItem` objects |
| 2. Qyr Translation | LLM transforms news into alien script | `broadcast_script.json` |
| 3. Visual Engineering | Generates ComfyUI prompts | `comfyui_prompts.json` |
| 4. ComfyUI Generation | Creates images (optional) | `images/*.png` |
| 5. ChatterboxReader Export | Formats dialogue for TTS | `anchor_dialogue_chatterbox.txt` |
| 6. Metadata | Writes run summary | `metadata.json` |

---

## Customizing Prompts

### LLM System Prompt (Qyr Translation)

The LLM prompt that generates the broadcast script is built from `config/lore_almanac.json`. This file contains:

#### Terminology Mapping

**Location:** `config/lore_almanac.json` → `"terminology"`

```json
{
  "terminology": {
    "money": "Paper Faith",
    "politics": "Recursive Stupidity",
    "war": "Kinetic Sport",
    "technology": "Strings & Sparks",
    "human": "Primate",
    "health": "Biological Patching",
    ...
  }
}
```

**To add new terms:** Add key-value pairs to the `terminology` object. The LLM is instructed to replace Earth terms with these Qyr equivalents.

#### Anchor-Unit 72 Personality

**Location:** `config/lore_almanac.json` → `"anchor_unit_72"`

```json
{
  "anchor_unit_72": {
    "designation": "Anchor-Unit 72",
    "personality": [
      "Clinical detachment from all primate affairs",
      "Bone-dry superiority complex",
      "Occasional flickers of reluctant fascination",
      ...
    ],
    "catchphrases": [
      "This is Anchor-Unit 72, reporting from the edge of irrelevance.",
      "Another rotation, another data dump from Sector 7G.",
      ...
    ],
    "sign_off": "This has been your Entropy Stream. The Qyr Interstellar Network reminds you: entropy is not a suggestion."
  }
}
```

**To modify personality:** Edit the `personality` array or add new `catchphrases`.

#### Full System Prompt Assembly

The system prompt is assembled in `modules/qyr_translator.py` in the `_build_system_prompt()` method (around line 70). The prompt instructs the LLM to:

1. Adopt Anchor-Unit 72's personality
2. Use Qyr terminology for all Earth concepts
3. Return a valid JSON with exactly 4 scenes (INTRO, STORY_1, STORY_2, OUTRO)
4. Keep dialogue between 2-5 sentences per scene

---

### Image Generation Prompts

Image prompts are generated in `modules/visual_engineer.py`. There are two types:

#### Subject Plate (Anchor-Unit 72)

**Location:** `modules/visual_engineer.py` → `_subject_prompt()` method (around line 95)

```python
ANCHOR_APPEARANCE = (
    "Anchor-Unit 72, a tall imposing alien humanoid with deep purple "
    "iridescent armored skin, four luminous amber eyes arranged in a "
    "diamond pattern on the face, angular jaw, no visible nose, thin "
    "slit mouth, elongated skull with subtle cranial ridges, wearing a "
    "sleek matte-black broadcast uniform with glowing cyan trim lines "
    "and the Qyr Interstellar Network emblem on the left chest"
)
```

**Full subject prompt template:**
```
medium close-up shot of {ANCHOR_APPEARANCE},
positioned on the LEFT side of frame (viewer's left),
direct eye contact with camera, all four eyes focused on viewer,
neutral authoritative expression,
bright solid green screen background (#00FF00 chroma key green),
{mood based on scene type},
sharp rim lighting along right side of face and shoulder,
key light from front-left illuminating face evenly,
fill light reducing harsh shadows,
broadcast studio setting, {QUALITY_SUFFIX}
```

**To modify Anchor-Unit 72's appearance:** Edit the `ANCHOR_APPEARANCE` constant at the top of `visual_engineer.py`.

#### Graphic Plate (News Graphics)

**Location:** `modules/visual_engineer.py` → `_graphic_prompt()` method (around line 130)

```python
positive = (
    f"head-on view of a floating rectangular holographic display frame, "
    f"positioned on the RIGHT side of frame (viewer's right), "
    f"the holographic screen shows: {visual_theme}, "
    f"glowing cyan and teal holographic edges, "
    f"translucent sci-fi UI elements, data readouts and alien glyphs "
    f"along the frame border, "
    f"bright solid green screen background (#00FF00 chroma key green), "
    ...
)
```

The `visual_theme` is pulled from the LLM-generated `stage_direction` for each scene.

#### Quality Suffix & Negative Prompt

**Location:** `modules/visual_engineer.py` (top of file)

```python
QUALITY_SUFFIX = (
    "cinematic lighting, sharp rim lighting from upper right, "
    "volumetric light, 8k resolution, ultra detailed, photorealistic, "
    "studio broadcast quality"
)

NEGATIVE_PROMPT = (
    "blurry, low quality, deformed, extra limbs, bad anatomy, "
    "watermark, text, logo, cropped, out of frame, duplicate, "
    "low resolution, jpeg artifacts, cartoon, anime, illustration"
)
```

#### Scene Mood Mapping

**Location:** `modules/visual_engineer.py` → `_mood_map` in `__init__()` (around line 75)

```python
self._mood_map = {
    "INTRO": "dramatic cold open mood, dark teal background ambiance...",
    "STORY_1": "serious investigative mood, warm amber accent lights...",
    "STORY_2": "ominous analytical mood, cool blue accent lights...",
    "OUTRO": "somber closing mood, deep indigo ambient glow...",
}
```

---

## Output Files

### broadcast_script.json

Complete broadcast script with all scenes:

```json
{
  "broadcast_title": "Entropy's Favorite Punching Bags",
  "scenes": [
    {
      "scene_id": "INTRO",
      "scene_title": "Sector 7G Update",
      "anchor_dialogue": "This is Anchor-Unit 72, reporting from...",
      "stage_direction": "Dark, muted colors..."
    },
    ...
  ],
  "raw_news": [...]
}
```

### comfyui_prompts.json

All image generation prompts:

```json
[
  {
    "scene_id": "INTRO",
    "subject_plate": {
      "positive": "medium close-up shot of Anchor-Unit 72...",
      "negative": "blurry, low quality...",
      "notes": "Scene: INTRO — ..."
    },
    "graphic_plate": {
      "positive": "head-on view of a floating rectangular holographic...",
      "negative": "...",
      "notes": "..."
    }
  },
  ...
]
```

### anchor_dialogue_chatterbox.txt

TTS-optimized script with:
- Expanded abbreviations (QIN → Q.I.N.)
- Normalized punctuation
- Paragraph breaks for natural pauses

### metadata.json

Run summary including:
- Generation timestamp
- News sources used
- ChatterboxReader stats (word count, estimated duration)
- ComfyUI generation stats (images generated, time taken)

---

## CLI Reference

```
usage: main.py [-h] [--model MODEL] [--ollama-url OLLAMA_URL]
               [--headlines HEADLINES] [--no-chatterbox]
               [--chatterbox-path CHATTERBOX_PATH] [--comfyui]
               [--comfyui-url COMFYUI_URL]
               [--comfyui-checkpoint COMFYUI_CHECKPOINT]
               [--subject-plates-only] [--graphic-plates-only]
               [--coqui-tts] [--tts-model TTS_MODEL] [--verbose]

Options:
  --model MODEL              Ollama model name (default: llama3.1)
  --ollama-url URL           Ollama API URL (default: http://localhost:11434)
  --headlines N              Max headlines to fetch (default: 8)

  --no-chatterbox            Skip ChatterboxReader export
  --chatterbox-path PATH     Path to ChatterboxReader

  --comfyui                  Enable ComfyUI image generation
  --comfyui-url URL          ComfyUI API URL (default: http://127.0.0.1:8188)
  --comfyui-checkpoint NAME  Checkpoint model to use
  --subject-plates-only      Only generate anchor images
  --graphic-plates-only      Only generate news graphics

  --coqui-tts                Also generate Coqui TTS audio (fallback)
  --tts-model MODEL          Coqui TTS model identifier

  -v, --verbose              Enable debug logging
```

---

## Troubleshooting

### "Only fetched N headline(s); need at least 4"

The pipeline requires at least 4 headlines (2 stories + intro/outro). Increase `--headlines` or check your internet connection.

### "Checkpoint 'X' not found in ComfyUI"

The specified checkpoint doesn't exist. Run with `-v` to see available checkpoints, or check ComfyUI's models folder.

### ComfyUI images not generating

1. Verify ComfyUI is running: `curl http://127.0.0.1:8188/system_stats`
2. Check the checkpoint name matches exactly
3. Run with `-v` for detailed logging

### Ollama not responding

1. Ensure Ollama is running: `ollama serve`
2. Verify the model is installed: `ollama list`
3. Pull the model if needed: `ollama pull llama3.1`

### ChatterboxReader script not copied

Verify the path in `run_qin.bat` matches your ChatterboxReader installation.

---

## License

This project is for personal/educational use. News content is sourced from public RSS feeds.

---

**"Entropy is not a suggestion."** — Anchor-Unit 72
