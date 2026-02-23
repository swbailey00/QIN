# QIN — The Qyr Interstellar Network

> *"Another rotation, another data dump from Sector 7G. The Primates persist. One assumes out of spite."*
> — Anchor-Unit 72

QIN is a fully automated AI news broadcast pipeline that transforms real-world RSS headlines into daily episodes of **The Entropy Stream** — a cynical alien newscast hosted by **Anchor-Unit 72**, Senior Entropy Stream Correspondent for the Qyr Interstellar Network.

The pipeline fetches live news, rewrites it through an alien analytical lens via a local LLM (Ollama), generates per-scene voiceover audio, produces AI-generated graphic plates (ComfyUI/SDXL), creates talking-head anchor videos (SadTalker), and assembles everything into a final broadcast MP4.

---

## What It Produces

Each daily run outputs a 9-scene broadcast covering:

| Scene | Qyr Name | Content |
|---|---|---|
| **INTRO** | Entropy Status | Cold open with entropy baseline and story teasers |
| **GLOBAL** | Planetary Chaos Dispatch | International news from a cosmic perspective |
| **US_NEWS** | Sector 7G-Alpha Regional Dispatch | US domestic news |
| **LOCAL_OZARKS** | Micro-Sector 7G-Alpha-Ozark Field Report | Springfield MO / Ozark Mountain region |
| **US_POLITICS** | Recursive Stupidity Dispatch | US political news with maximum sardonic energy |
| **WAR_SPORTS** | Kinetic Sport Roundup | Global conflicts reported as sports commentary |
| **SPONSOR** | Paid Transmission | A spoofed human ad read, delivered under duress |
| **FLUFF** | Primate Behavioral Archive | Lighter news, anthropological field report tone |
| **OUTRO** | End Transmission | Entropy summary and sign-off |

The Qyr translate all Earth concepts into their own terminology: money is *Paper Faith*, wars are *Kinetic Sport*, politicians are *Recursive Stupidity operators*, the USA is *Sector 7G-Alpha*, and so on.

---

## Architecture

```
RSS Feeds (30+ sources)
        │
        ▼
  news_fetcher.py          ← Categorized RSS ingestion, deduplication, deprioritization
        │
        ▼
  qyr_translator.py        ← 9 focused LLM calls (one per scene), article scraping, Qyr translation
        │
        ▼
  script_editor.py         ← Post-translation quality pass (fact accuracy, word count, format)
        │
        ▼
  visual_engineer.py       ← ComfyUI-ready image prompts per scene
        │
  ┌─────┴──────┐
  ▼            ▼
comfyui_       chatterbox_exporter.py  ← Per-scene dialogue TTS export
generator.py   │
(SDXL images)  ▼
           ChatterboxReader TTS → per-scene WAV files
                │
                ▼
           sadtalker_runner.py   ← Talking-head anchor video (per scene, VRAM-isolated)
                │
                ▼
           video_assembler.py    ← FFmpeg: opening + scenes + closing → broadcast_final.mp4
```

### LLM Architecture

The translator uses a **9-call per-scene architecture** rather than generating all scenes in one prompt. Each story scene receives:
- Its own dedicated LLM call
- Only its category's news items (1–3 articles with full scraped text)
- Scene-specific instructions and word-count minimums
- A 4,000 token output budget (vs. running out of room in a single-call approach)

The LLM selects one story per category, commits to it with a `SELECTED:` line, and writes the scene from that article only — preventing hallucination and story blending.

---

## Pipeline Steps

1. **News Ingestion** — Fetch up to 3 headlines per category from categorized RSS feeds
2. **Qyr Translation** — 9 focused LLM calls produce scene dialogue in the alien voice
3. **Script Editing** — Quality pass checks word counts, format, and accuracy
4. **Visual Prompts** — Generate ComfyUI-ready image prompts per scene
5. **Image Generation** *(optional)* — SDXL via ComfyUI produces 1344×768 graphic plates
6. **TTS Export** — Per-scene dialogue written to `.txt` files for ChatterboxReader
7. **TTS Audio** *(optional)* — ChatterboxReader synthesizes per-scene `.wav` files with voice cloning
8. **Talking-Head Video** *(optional)* — SadTalker generates Anchor-Unit 72 anchor videos per scene
9. **Broadcast Assembly** *(optional)* — FFmpeg concatenates opening sequence + scenes + closing into final MP4

---

## Requirements

### Core (always required)
- Python 3.10+
- [Ollama](https://ollama.ai) running locally with a model pulled (default: `llama3.1`)
- Python packages: `feedparser`, `requests`, `beautifulsoup4`

### Optional components

| Component | Purpose | Required for |
|---|---|---|
| [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | AI image generation | `--comfyui` |
| SDXL checkpoint + Refiner | Graphic plate images | `--comfyui` |
| [ChatterboxReader](https://github.com/resemble-ai/chatterbox) | High-quality voice-cloned TTS | `--chatterbox-tts` |
| [SadTalker](https://github.com/OpenTalker/SadTalker) | Talking-head anchor video | `--sadtalker` |
| FFmpeg (on PATH) | Final broadcast assembly | `--sadtalker` (auto) |
| Coqui TTS | Fallback TTS (lower quality) | `--coqui-tts` |

---

## Installation

```bash
git clone https://github.com/swbailey00/QIN.git
cd QIN/qin_pipeline

pip install feedparser requests beautifulsoup4
# Optional:
pip install newspaper3k   # article scraping fallback
pip install TTS           # Coqui TTS fallback
```

Pull an Ollama model:
```bash
ollama pull llama3.1
```

---

## Usage

### Interactive launcher (Windows)
```
run_qin.bat
```
Provides an interactive menu for all pipeline options.

### Command line

**Minimal run** (script + text export only):
```bash
python main.py
```

**Full broadcast** (all steps):
```bash
python main.py --comfyui --chatterbox-tts --sadtalker
```

**Re-assemble an existing output** (skip full pipeline):
```bash
python main.py --assemble-only --output-dir outputs/2026-02-23
```

### All flags

```
--model              Ollama model name (default: llama3.1)
--ollama-url         Ollama API URL (default: http://localhost:11434)
--items-per-category Max news items fetched per category (default: 3)

--comfyui            Generate graphic plates via ComfyUI
--comfyui-url        ComfyUI API URL (default: http://127.0.0.1:8188)
--no-refiner         Use simple SDXL instead of SDXL+Refiner workflow
--subject-plates-only  Only generate Anchor-Unit 72 subject plates
--graphic-plates-only  Only generate story graphic plates
--resize-visuals     Letterbox ComfyUI output to 1280×720

--chatterbox-tts     Synthesize per-scene WAV files via ChatterboxReader
--chatterbox-reader-path  Path to ChatterboxReader install
--voice-ref          Narrator reference WAV for voice cloning
--no-chatterbox      Skip dialogue text export entirely

--coqui-tts          Generate audio via Coqui TTS (fallback)
--tts-model          Coqui model ID

--sadtalker          Generate talking-head anchor videos
--sadtalker-dir      Path to SadTalker installation
--no-assemble        Skip final FFmpeg broadcast assembly

--assemble-only      Re-run assembly on an existing output directory
--output-dir         Target directory for --assemble-only

--skip-editor        Skip the post-translation quality pass
--opening-sequence   Path to broadcast opening sequence MP4
--closing-sequence   Path to broadcast closing sequence MP4
--verbose / -v       Debug logging
```

---

## Output Structure

```
outputs/YYYY-MM-DD/
├── broadcast_script.json          ← Full 9-scene script (JSON)
├── comfyui_prompts.json           ← Visual prompts per scene
├── metadata.json                  ← Run stats and asset manifest
├── broadcast_final.mp4            ← Assembled broadcast (if --sadtalker)
├── scenes/
│   ├── INTRO/
│   │   ├── INTRO_dialogue.txt     ← TTS-ready dialogue
│   │   ├── INTRO_dialogue.wav     ← Synthesized audio
│   │   └── INTRO_graphic_plate.png
│   ├── GLOBAL/
│   ├── US_NEWS/
│   ├── LOCAL_OZARKS/
│   ├── US_POLITICS/
│   ├── WAR_SPORTS/
│   ├── SPONSOR/
│   ├── FLUFF/
│   └── OUTRO/
├── sadtalker/
│   ├── INTRO/INTRO_anchor.mp4
│   ├── ...
│   └── final/                     ← Flat copies for easy import
└── combined/
    └── full_broadcast_dialogue.txt
```

---

## News Sources

The pipeline draws from 30+ RSS feeds, organized by segment:

- **GLOBAL**: BBC World/Europe/Asia, Al Jazeera, Google News, Reddit r/worldnews
- **US_NEWS**: NPR, BBC US/Canada, Google US News, Reddit r/news
- **LOCAL_OZARKS**: OzarksFirst, KY3, Springfield News-Leader, Joplin Globe, Google News (Ozarks)
- **US_POLITICS**: Breitbart, Jacobin, Common Dreams, Google Politics, Reddit r/politics *(ideologically balanced — the Qyr have equal contempt for all factions)*
- **WAR_SPORTS**: Al Jazeera, BBC Middle East, Reddit r/UkrainianConflict, r/geopolitics
- **FLUFF**: Mental Floss, BBC Science, ZeroHedge, Reddit r/UpliftingNews, r/entertainment

Story selection within each category:
- International stories float above US-centric headlines in GLOBAL
- Hard news events float above opinion/essay pieces in US_POLITICS
- The LLM makes the final editorial call, selecting one story per scene

---

## The Qyr Universe

**Anchor-Unit 72** is a Qyr — an ancient, vastly intelligent extraterrestrial species that has observed Earth for millennia. To the Qyr, humans are a fascinating, chaotic, short-lived species studied the way biologists study insects.

The Qyr viewing audience bets on human outcomes, cosplays as recurring political figures, forms fan factions (Team Escalation vs Team Capitulation), and tracks entropy coefficients like sports statistics.

### Terminology Map (sample)

| Earth term | Qyr equivalent |
|---|---|
| Money / Currency | Paper Faith |
| War / Conflict | Kinetic Sport |
| Politics | Recursive Stupidity |
| Humans | Primates / Short-Lived |
| USA | Sector 7G-Alpha |
| Russia | Sector 7G-Omega |
| Earth | Sector 7G |
| Technology | Strings & Sparks |
| Scientists | Professional squinters |
| Elections | Recursive Stupidity selection rituals |
| Casualties | Player ejections |

### Visual Aesthetic

1970s retro science fiction illustration style — vintage sci-fi magazine cover painting, NASA concept art, retro-futurist industrial design. Color palette drawn from Anchor-Unit 72's appearance: iridescent purple skin, amber eyes, cyan trim, matte-black uniform against deep space.

---

## Configuration

The Qyr lore, terminology, anchor personality, and visual aesthetic are all defined in:

```
qin_pipeline/config/lore_almanac.json
```

Edit this file to add terminology, adjust Anchor-Unit 72's catchphrases, or change the visual style directive fed to ComfyUI.

---

## License

This project is for personal/creative use. The news content processed by the pipeline remains the property of its original sources.
