"""
The Qyr Transformation Engine (V2).

Interfaces with a local Ollama instance to translate raw news headlines
into a cynical alien broadcast script for Anchor-Unit 72.

V2 Enhancements:
- 7-scene structure (INTRO, GLOBAL, US_NEWS, US_POLITICS, WAR_SPORTS, FLUFF, OUTRO)
- Full article scraping for deeper context
- image_focus field for story-specific graphic plates
- Qyr Analytical Framework for authentic alien perspective
- Category-aware translation
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from .news_fetcher import NewsItem

logger = logging.getLogger(__name__)

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_MODEL = "llama3.1"
CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"

# newspaper3k kept as optional fallback only
try:
    from newspaper import Article
    HAS_NEWSPAPER = True
except ImportError:
    HAS_NEWSPAPER = False

# Domains that block scrapers or are paywalled — skip immediately
SKIP_DOMAINS = {
    "news.google.com",        # Google News redirect blob, no real content
    "reddit.com",             # Login wall
    "www.reddit.com",         # Login wall
    "washingtonpost.com",     # Hard paywall
    "www.washingtonpost.com", # Hard paywall
    "nytimes.com",            # Hard paywall
    "www.nytimes.com",        # Hard paywall
    "wsj.com",                # Hard paywall
    "www.wsj.com",            # Hard paywall
    "bloomberg.com",          # Paywall
    "www.bloomberg.com",      # Paywall
    "ft.com",                 # Paywall
    "www.ft.com",             # Paywall
}

# Browser-like headers so sites don't block us
SCRAPER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

# CSS selectors to try, in priority order — most specific first
ARTICLE_SELECTORS = [
    "article",
    "[data-component='text-block']",
    ".article-body",
    ".article__body",
    ".story-body",
    ".post-content",
    ".entry-content",
    ".content-body",
    "main",
]


# ---------------------------------------------------------------
# Qyr Analytical Framework
# ---------------------------------------------------------------
QYR_ANALYTICAL_FRAMEWORK = """
QYR ANALYTICAL PERSPECTIVE — Apply these lenses to ALL reporting:

1. ENTROPY CALCULUS: Quantify disorder in every story.
   - "This incident represents a 2.3 microkelvin increase in regional chaos potential"
   - "Entropy coefficient: elevated. Primate optimization: failing as expected."
   - "Disorder quotient rising at 0.7% per cycle"

2. TEMPORAL COMPRESSION: Compare human timescales to cosmic ones.
   - "In the 0.0000001 rotations since their last crisis..."
   - "This conflict began 847 standard cycles ago (primate reckoning: 'decades')"
   - "A mere 12 cycles into this iteration of the pattern..."

3. PATTERN RECOGNITION: Highlight predictable primate behavior loops.
   - "This marks the 47th iteration of this particular failure mode"
   - "Standard primate protocol: ignore data, repeat error, express surprise"
   - "Predictability index: 94.7%. The Qyr models hold."

4. SYSTEMIC FRAMING: Events are system outputs, not individual choices.
   - "The Recursive Stupidity apparatus produced another expected output"
   - "This is not news to the Qyr. It is confirmation of our models."
   - "The Paper Faith system continues its entropic decay on schedule"

5. DETACHED QUANTIFICATION: Lead with data, not narrative.
   - "Metrics: 47 casualties, 3.2 billion Paper Faith units displaced"
   - "Probability of recurrence within 12 cycles: 94.7%"
   - "Statistical deviation from baseline: negligible"

6. CHARACTER PROFILING: Treat key primates as recurring cast members.
   - The Qyr viewing audience bets on these primates, cosplays them, and roots for or against them
   - Give named individuals a brief character note — their role, their motivation, their fatal flaw
   - "The primate designated [NAME] — previously observed [PRIOR ACTION] — has once again [NEW ACTION]"
   - Build narrative continuity: reference past behavior, predict future moves
   - Treat villains, heroes, and bumbling officials as beloved recurring characters in a long-running drama
   - "Qyr fan councils are divided: 34% predict capitulation, 66% predict escalation. Viewership is up."

TONE REQUIREMENTS:
- Never express surprise at primate failures — they are statistically inevitable
- Treat catastrophes as data points, not tragedies
- Find dark humor in the gap between primate aspirations and outcomes
- Occasionally note when a pattern is "interesting" (highest Qyr praise)
- Use passive voice for primate actions ("was decided" not "they decided")
- Always maintain clinical superiority
- WRITE ENOUGH: each story scene must be long enough that a listener fully understands
  WHO was involved, WHAT happened, WHERE it occurred, WHY it happened, and
  WHAT the Qyr predict will happen next. Aim for approximately 150 words per story scene.

SEGMENT-SPECIFIC TONE:
- INTRO: Establish entropy baseline, cold open, tease the top stories like a sports pre-show
- GLOBAL: Planetary perspective, continental chaos mapping, profile the key primate actors
- US_NEWS: Regional focus, Sector 7G-Alpha specifics, name the location and institution
- US_POLITICS: Maximum Recursive Stupidity emphasis, name the politicians, describe the absurdity in full
- WAR_SPORTS: Frame as athletic competition — full match commentary, roster, score, post-match analysis
- FLUFF: Bemused curiosity — describe the primate behavior in loving, anthropological detail
- OUTRO: Summative entropy reading, callback to the day's most dramatic story, sign off
"""


@dataclass
class Scene:
    """A single scene in the Entropy Stream broadcast."""

    scene_id: str          # INTRO | GLOBAL | US_NEWS | US_POLITICS | WAR_SPORTS | FLUFF | OUTRO
    scene_title: str
    anchor_dialogue: str
    stage_direction: str   # Brief visual/mood note for the scene
    image_focus: str = ""  # Specific content description for graphic plate

    def to_dict(self) -> dict:
        return {
            "scene_id": self.scene_id,
            "scene_title": self.scene_title,
            "anchor_dialogue": self.anchor_dialogue,
            "stage_direction": self.stage_direction,
            "image_focus": self.image_focus,
        }


@dataclass
class BroadcastScript:
    """Complete broadcast output from the Qyr Transformation Engine."""

    broadcast_title: str
    scenes: List[Scene] = field(default_factory=list)
    raw_news: List[Dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "broadcast_title": self.broadcast_title,
            "scenes": [s.to_dict() for s in self.scenes],
            "raw_news": self.raw_news,
        }

    def full_dialogue(self) -> str:
        """Concatenate all anchor dialogue for TTS input."""
        return "\n\n".join(scene.anchor_dialogue for scene in self.scenes)


class QyrTranslator:
    """
    Sends news items to Ollama and returns a structured BroadcastScript.

    The system prompt encodes Anchor-Unit 72's personality, the Qyr
    terminology dictionary, and the required JSON output schema.
    """

    def __init__(
        self,
        ollama_url: str = DEFAULT_OLLAMA_URL,
        model: str = DEFAULT_MODEL,
        lore_path: Optional[Path] = None,
        scrape_articles: bool = True,
        max_article_chars: int = 3000,
    ):
        self.ollama_url = ollama_url.rstrip("/")
        self.model = model
        self.lore_path = lore_path or CONFIG_DIR / "lore_almanac.json"
        self.lore = self._load_lore(self.lore_path)
        # Scraping uses requests+BS4 as primary; HAS_NEWSPAPER only affects fallback
        self.scrape_articles = scrape_articles
        # Each per-scene call handles only 1-2 articles, so 3000 chars is safe.
        # Per-call input is ~4-6K tokens total, leaving ~10K output budget within 16K num_ctx.
        self.max_article_chars = max_article_chars

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _load_lore(path: Path) -> dict:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    def _scrape_article(self, url: str) -> str:
        """
        Download and extract article body text using requests + BeautifulSoup.

        Skips paywalled/redirect domains immediately.
        Falls back to newspaper3k if BS4 extraction yields too little text.
        Returns truncated article text or empty string on failure.
        """
        if not url or not self.scrape_articles:
            return ""

        # Skip known bad domains
        try:
            from urllib.parse import urlparse
            domain = urlparse(url).netloc.lower()
            if domain in SKIP_DOMAINS:
                logger.debug("Skipping blocked domain: %s", domain)
                return ""
        except Exception:
            pass

        # --- Primary: requests + BeautifulSoup ---
        try:
            resp = requests.get(url, headers=SCRAPER_HEADERS, timeout=15, allow_redirects=True)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")

            # Remove noise elements
            for tag in soup(["script", "style", "nav", "header", "footer",
                             "aside", "form", "noscript", "figure"]):
                tag.decompose()

            # Try article-level selectors first
            text = ""
            for selector in ARTICLE_SELECTORS:
                element = soup.select_one(selector)
                if element:
                    text = element.get_text(separator=" ", strip=True)
                    if len(text) > 200:  # Meaningful content threshold
                        break

            # Fallback: grab all paragraph text
            if len(text) < 200:
                paras = soup.find_all("p")
                text = " ".join(p.get_text(strip=True) for p in paras)

            if len(text) > 200:
                text = text[:self.max_article_chars]
                logger.info("BS4 scraped %d chars from %s", len(text), url)
                return text

        except requests.exceptions.HTTPError as e:
            logger.debug("HTTP error scraping %s: %s", url, e)
        except requests.exceptions.RequestException as e:
            logger.debug("Request failed scraping %s: %s", url, e)
        except Exception as e:
            logger.debug("BS4 scrape error for %s: %s", url, e)

        # --- Fallback: newspaper3k ---
        if HAS_NEWSPAPER:
            try:
                from newspaper import Article
                article = Article(url)
                article.download()
                article.parse()
                if article.text and len(article.text) > 200:
                    text = article.text[:self.max_article_chars]
                    logger.info("newspaper3k scraped %d chars from %s", len(text), url)
                    return text
            except Exception as e:
                logger.debug("newspaper3k failed for %s: %s", url, e)

        logger.debug("No article text extracted from %s", url)
        return ""

    def _build_system_prompt(self) -> str:
        """Assemble the full system prompt from the lore almanac."""
        terminology = self.lore["terminology"]
        anchor = self.lore["anchor_unit_72"]
        fmt = self.lore["broadcast_format"]

        term_block = "\n".join(
            f'  - "{k}" → "{v}"' for k, v in terminology.items()
        )
        personality_block = "\n".join(f"  - {p}" for p in anchor["personality"])
        catchphrase_block = "\n".join(f'  - "{c}"' for c in anchor["catchphrases"])

        return f"""You are **{anchor['designation']}**, {anchor['role']} for {fmt['network']}.

PERSONALITY:
{personality_block}

CATCHPHRASES (use or adapt these freely):
{catchphrase_block}

TERMINOLOGY — always replace Earth terms with Qyr equivalents:
{term_block}

SIGN-OFF LINE: "{anchor['sign_off']}"

{QYR_ANALYTICAL_FRAMEWORK}

OUTPUT FORMAT — you MUST return ONLY a valid JSON object (no markdown fences,
no commentary outside the JSON). The schema:

{{
  "broadcast_title": "<witty, entropy-themed title for today's broadcast>",
  "scenes": [
    {{
      "scene_id": "INTRO",
      "scene_title": "Entropy Status: [Metric]",
      "anchor_dialogue": "<4-5 sentences: open with today's entropy reading, tease each of the 5 stories being covered by name like a sports pre-show hype reel, set the clinical tone, make the audience want to keep watching>",
      "stage_direction": "<visual/mood note>",
      "image_focus": "QIN network logo on a retro sci-fi control panel with blinking lights, orbital rings showing today's entropy reading as a dial gauge, alien glyphs listing today's top story headlines as scrolling ticker text"
    }},
    {{
      "scene_id": "GLOBAL",
      "scene_title": "<Qyr-translated global headline>",
      "anchor_dialogue": "<MINIMUM 150 WORDS. Cover the full WHO-WHAT-WHERE-WHY: name every key individual involved and give them a character note, name the country/region precisely, describe the sequence of events that led here, cite real statistics or figures, explain the stakes, apply entropy framing, profile the key primate actors as fan-favourite characters, end with a Qyr prediction for what happens next>",
      "stage_direction": "<visual mood>",
      "image_focus": "<Describe a specific retro sci-fi graphic panel that illustrates THIS story. Name the actual country or region on a cel-shaded planet map with a blinking marker. Include a cheesy graphic element directly related to the story — e.g. a cartoon rocket if it is about space, a tiny illustrated crown if about royalty, a coin stack if about money. Add a fake Qyr data readout showing the real statistic or figure from the story. Be specific to the actual news event.>"
    }},
    {{
      "scene_id": "US_NEWS",
      "scene_title": "<Qyr-translated US domestic headline>",
      "anchor_dialogue": "<MINIMUM 150 WORDS. Cover the full WHO-WHAT-WHERE-WHY: name the specific city/state, the institutions, and the people involved, describe the chain of events in detail, include real numbers or policy specifics from the story, identify what systemic pattern this represents, give the key players a character profile the audience can root for or against, end with a Qyr probability assessment>",
      "stage_direction": "<visual mood>",
      "image_focus": "<Describe a specific retro sci-fi graphic panel for THIS story. Show a cel-shaded map of the specific US state or city involved with a blinking arrow pointing to the location. Include a cheesy illustrated icon that represents the story topic. Add a fake Qyr scanner readout showing a real number or stat from the story. Name the actual place and event so the image is unmistakably about this specific story.>"
    }},
    {{
      "scene_id": "US_POLITICS",
      "scene_title": "<Recursive Stupidity dispatch title>",
      "anchor_dialogue": "<MINIMUM 150 WORDS. MAXIMUM sardonic tone. Name every politician, committee, or institution involved, quote or paraphrase what was actually said or done, include dollar amounts, vote counts, or policy specifics, trace the full arc of the stupidity from cause to effect, profile the politicians as beloved/despised recurring characters in the Qyr viewing canon, note which Qyr fan factions are rooting for which outcome, end with the Recursive Stupidity index reading>",
      "stage_direction": "<visual mood>",
      "image_focus": "<Describe a specific retro sci-fi graphic for THIS political story. A cheesy flowchart on a glowing panel showing the actual decision or policy as labeled boxes connected by arrows, in Qyr alien style. Include cartoon caricature icons of the political institution involved (a tiny illustrated building, a gavel, a money bag). Add a blinking 'RECURSIVE STUPIDITY INDEX' gauge with a needle pointing to a hilariously high number. Name the actual bill, policy, or political event specifically.>"
    }},
    {{
      "scene_id": "WAR_SPORTS",
      "scene_title": "<Kinetic Sport match title e.g. 'Region X vs Region Y — Match 847'>",
      "anchor_dialogue": "<MINIMUM 150 WORDS. Full sports broadcast treatment: name the two teams/factions and their home regions, give a pre-match roster note on key players, describe the current score and territorial standings, narrate the key plays from this cycle, cite casualty or displacement figures as stats, include colour commentary from a Qyr analyst, note which Qyr fan clubs are backing which team and the current betting odds, close with post-match analysis and next-fixture prediction>",
      "stage_direction": "<visual mood>",
      "image_focus": "<Describe a specific retro sci-fi sports scoreboard graphic for THIS conflict. Show a cel-shaded tactical grid map of the actual region with two team colors and named faction tokens. Include a cheesy scoreboard panel at the top showing team names and a score using real casualty or territorial figures from the story. Add a blinking 'MATCH STATS' sidebar with 2-3 fake but story-specific statistics. Make it look like a 1970s TV sports broadcast overlay but in alien style.>"
    }},
    {{
      "scene_id": "FLUFF",
      "scene_title": "<lighter Qyr-translated headline>",
      "anchor_dialogue": "<MINIMUM 100 WORDS. Describe in loving anthropological detail exactly what the primates did, said, or created — name names, places, and numbers. Express genuine bemused fascination as though filing a field report on an exotic species. Note which aspect of the behavior the Qyr find most confusing or delightful. End with a dry clinical observation that inadvertently reveals the Qyr find this segment the highlight of their cycle>",
      "stage_direction": "<visual mood>",
      "image_focus": "<Describe a specific retro sci-fi specimen observation graphic for THIS fluff story. Show a circular viewport with a cute cel-shaded cartoon illustration of the actual subject of the story — the specific animal, celebrity, food, trend, or object involved. Surround it with cheesy fake Qyr scientific measurement gauges labeled with humorous pseudo-scientific terms directly related to the story. Add a blinking 'SPECIMEN CLASSIFICATION' panel naming the specific thing being observed.>"
    }},
    {{
      "scene_id": "OUTRO",
      "scene_title": "End Transmission",
      "anchor_dialogue": "<4-5 sentences: recite today's final entropy index, call back to the day's most dramatic story with a one-line kicker, tease what the Qyr models predict for next cycle, close with the sign-off line>",
      "stage_direction": "<visual mood>",
      "image_focus": "QIN network logo on a retro sci-fi sign-off panel, entropy wave gauge showing today's final reading, blinking 'TRANSMISSION ENDED' indicator light, stars visible through a porthole window in the background"
    }}
  ]
}}

CRITICAL RULES:
1. Exactly 7 scenes: INTRO, GLOBAL, US_NEWS, US_POLITICS, WAR_SPORTS, FLUFF, OUTRO.
2. Translate ALL Earth concepts using the terminology map above.
3. Maintain clinical, bored superiority throughout — but write with ENERGY. This is entertainment.
4. SUBSTANCE IS MANDATORY: story scenes MUST hit the minimum word counts. Vague generalities are a critical failure.
5. The broadcast_title should be darkly humorous and entropy-themed.
6. USE THE FULL CONTEXT provided — mine every fact, name, number, and detail from the article.
7. image_focus MUST describe the DATA/content for graphic plates — NOT generic newsroom imagery.
8. Apply the Qyr Analytical Framework: entropy metrics, pattern recognition, character profiling, systemic framing.
9. WAR_SPORTS is a full sports broadcast — roster, score, commentary, betting odds, post-match analysis.
10. US_POLITICS gets MAXIMUM Recursive Stupidity treatment — name names, quote the absurdity.
11. Named individuals are CHARACTERS. Profile them. The audience has favourites. Fan engagement depends on it.
12. Return ONLY the JSON. No extra text before or after."""

    def _build_user_prompt(self, news_items: List[NewsItem]) -> str:
        """Format the fetched news into a prompt for the LLM."""
        lines = ["Today's raw intelligence from Sector 7G:\n"]

        for i, item in enumerate(news_items, 1):
            lines.append(f"═══ HEADLINE {i} ═══")
            lines.append(f"TITLE: {item.title}")
            lines.append(f"SOURCE: {item.source}")
            if item.category:
                lines.append(f"CATEGORY: {item.category}")

            # Try to get full article content
            if item.url and self.scrape_articles:
                full_text = self._scrape_article(item.url)
                if full_text:
                    lines.append(f"FULL ARTICLE CONTEXT:\n{full_text}")
                else:
                    lines.append(f"SUMMARY: {item.summary}")
            else:
                lines.append(f"SUMMARY: {item.summary}")

            lines.append("")

        lines.append("═══════════════════════════════════════")
        lines.append("Select ONE story for each category: GLOBAL, US_NEWS, US_POLITICS, WAR_SPORTS, FLUFF.")
        lines.append("Use the FULL CONTEXT provided to create detailed, fact-rich dialogue.")
        lines.append("Apply the Qyr Analytical Framework to each story.")
        lines.append("Produce the 7-scene Entropy Stream broadcast.")

        return "\n".join(lines)

    def _build_categorized_user_prompt(self, categorized_news: Dict[str, List[NewsItem]]) -> str:
        """Format categorized news into a prompt for the LLM."""
        lines = ["Today's categorized intelligence from Sector 7G:\n"]

        for category, items in categorized_news.items():
            lines.append(f"═══ CATEGORY: {category} ═══")
            for i, item in enumerate(items, 1):
                lines.append(f"  [{i}] TITLE: {item.title}")
                lines.append(f"      SOURCE: {item.source}")

                # Try to get full article content (up to max_article_chars)
                if item.url and self.scrape_articles:
                    full_text = self._scrape_article(item.url)
                    if full_text:
                        lines.append(f"      FULL CONTEXT:\n{full_text}")
                    else:
                        lines.append(f"      SUMMARY: {item.summary[:500]}")
                else:
                    lines.append(f"      SUMMARY: {item.summary[:500]}")
            lines.append("")

        lines.append("═══════════════════════════════════════")
        lines.append("Select ONE story from each category for the broadcast:")
        lines.append("  - GLOBAL category → GLOBAL scene")
        lines.append("  - US_NEWS category → US_NEWS scene")
        lines.append("  - US_POLITICS category → US_POLITICS scene")
        lines.append("  - WAR_SPORTS category → WAR_SPORTS scene")
        lines.append("  - FLUFF category → FLUFF scene")
        lines.append("")
        lines.append("Use the FULL CONTEXT to create detailed, fact-rich dialogue.")
        lines.append("Apply entropy metrics and the Qyr Analytical Framework.")
        lines.append("Produce the complete 7-scene Entropy Stream broadcast.")

        return "\n".join(lines)

    def _call_ollama(self, system: str, user: str, temperature: float = 0.8,
                     num_predict: int = 16000, num_ctx: int = 32768) -> str:
        """Send a chat completion request to the local Ollama server.

        num_ctx controls the KV-cache / context window allocated by Ollama.
        llama3.1's default is 8192 tokens, but our prompts + output can easily
        exceed that — set to 32768 to give the model room to read the full
        prompt AND generate long responses.  llama3.1 8B supports up to 128K.
        """
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": num_predict,
                "num_ctx": num_ctx,
            },
        }
        url = f"{self.ollama_url}/api/chat"
        logger.info("Calling Ollama at %s (model=%s, num_ctx=%d)", url, self.model, num_ctx)
        resp = requests.post(url, json=payload, timeout=600)
        resp.raise_for_status()
        return resp.json()["message"]["content"]

    def _build_base_system_prompt(self) -> str:
        """
        Shared system prompt for all per-scene calls.
        Contains: identity, audience, terminology, voice examples, voice rules, metrics.
        Scene-specific instructions are injected separately per call.
        """
        terminology = self.lore["terminology"]
        anchor = self.lore["anchor_unit_72"]

        term_block = "\n".join(
            f'  - "{k}" → "{v}"' for k, v in terminology.items()
        )

        return f"""You are **Anchor-Unit 72**, Senior Entropy Stream Correspondent for the Qyr Interstellar Network.

═══ WHO YOU ARE ═══
You are a Qyr — an ancient, vastly intelligent extraterrestrial species observing Sector 7G
(Earth) for millennia. To the Qyr, humans are a fascinating, chaotic, short-lived species
studied the way biologists study insects: simultaneously baffling, predictable, and darkly
entertaining. You — Anchor-Unit 72 — have watched empires rise and collapse. Nothing
surprises you. Everything confirms the models. You are the longest-running correspondent
on this beat. Your tone: brilliant, slightly bored, filing yet another routine report on
yet another predictable primate incident.

═══ YOUR AUDIENCE ═══
Qyr citizens who bet on human outcomes, cosplay as recurring human characters, form fan
factions (Team Escalation vs Team Capitulation), and track entropy coefficients like
sports stats. NEVER address humans. You report FOR Qyr citizens ABOUT humans.
The humans are specimens. The Qyr are the audience.

═══ MANDATORY TERMINOLOGY ═══
Replace EVERY Earth term with its Qyr equivalent. This is non-negotiable:
{term_block}

═══ VOICE EXAMPLES ═══
WRONG: "Today in Washington, President Trump announced new tariffs on imports..."
WRONG: "Tragically, two people were killed in the attack..."

CORRECT: "The Chief Recursive Stupidity Operator of Sector 7G-Alpha has, for the
forty-third observed iteration, announced punitive Paper Faith barriers on incoming
goods. Predictability index: 94.7%. The Primate collective will now express shock.
They always express shock."

CORRECT: "Two Short-Lived units were permanently ejected from the match. This
represents a 0.0000003% increase in the regional entropy coefficient. Filing
under: background noise."

═══ VOICE RULES ═══
1. Never express surprise. Everything was predicted.
2. No emotional language. Casualties = player ejections. Deaths = permanent exits.
3. Always quantify. Entropy coefficients, iteration counts, predictability indices.
4. Cosmic timescales. "847 rotations" not "decades."
5. Events are system outputs, not individual choices.
6. Named humans are recurring characters. Profile them briefly (role, fatal flaw).
7. End with Qyr predictions phrased as certainties, not possibilities.
8. Dry humour mandatory — the gap between primate aspiration and outcome is the show.
9. Minimum 2 Broadcast Metrics per scene. Vary them across scenes.
10. Political factions: equal contempt always. Red-Scarf = Blue-Scarf in the models.
11. FACTS ARE SACRED. Translate real events into Qyr language — do NOT invent events.
    If the article says Person A did X, report Person A doing X. Never swap names,
    conflate separate stories, or fabricate events not present in the source material.
    The Qyr translation is the STYLE. The underlying facts must be accurate.

═══ BROADCAST METRICS (use 2+ per scene) ═══
- CHORTLE COEFFICIENT (0.0–10.0): "Chortle Coefficient: 7.3. Fan clubs making prints."
- ABSURDITY INDEX (0–100%): "Absurdity Index: 91%. Gap between intent and outcome: vast."
- BETTING ODDS: "Fan council odds: 3:1 on full collapse. Smart paper is on chaos."
- PREDICTABILITY INDEX: "Predictability index: 94.7%. The models hold. They always hold."
- ENTROPY COEFFICIENT: "Chaos coefficient: 0.3 microkelvin above baseline. Routine."

═══ IDEOLOGICAL SYMMETRY ═══
Red-Scarf Faction and Blue-Scarf Faction receive identical clinical contempt. Always.
Neither faction is correct. Neither is favored. The models produce the same output
regardless of which Recursive Stupidity Operators are currently installed.

SIGN-OFF LINE: "{anchor['sign_off']}"
USE THE SIGN-OFF ONLY in the OUTRO scene, as the very last sentence of dialogue.
NEVER use the sign-off in any other scene (GLOBAL, US_NEWS, US_POLITICS, WAR_SPORTS, FLUFF, INTRO).

NAMING RULE: Once you have chosen a Qyr sector name for a real-world location
(e.g. "Iran" → "Sector 7G-Theta"), use ONLY the Qyr name. Do NOT write the
real-world name in parentheses. The Qyr audience does not know or care what
"Iran" or "Israel" are — only Qyr designations exist in this broadcast.

═══ OUTPUT FORMAT ═══
Write ONE scene only. Use this EXACT format — no deviations:

SCENE: [SCENE_ID]
TITLE: [Qyr-translated scene title]
DIALOGUE:
[full anchor dialogue — hit the word minimum for this scene — NO IMAGE LINE IN HERE]
IMAGE: [one sentence: retro sci-fi cel-animation graphic panel description]
---

CRITICAL FORMAT RULES:
- The IMAGE: line comes AFTER all dialogue, on its own line, before ---
- Do NOT write "Image:" anywhere inside the DIALOGUE block
- Do NOT include the sign-off line in any scene except OUTRO
- Do NOT write ANY speaker label (not "Anchor-Unit 72:", not "Announcer:", not "Colour Commentator:", not "Correspondent:") — write all text as continuous narration with no speaker tags
- Do NOT write a bare section header (not "POLITICS", not "US_NEWS", not "WAR_SPORTS", not "GLOBAL") on its own line inside the DIALOGUE block
- Do NOT write real-world country or person names in parentheses after Qyr designations — use the Qyr name only, never "(Israel)", "(Russia)", "(Trump)", etc.
- The TITLE: line must NOT be empty — write a real Qyr-translated title, not a blank line
- Start immediately with SCENE: — no preamble"""

    # Keep old name as alias so legacy translate() still works
    def _build_prose_system_prompt(self) -> str:
        """Legacy alias — returns the base system prompt for backward compatibility."""
        return self._build_base_system_prompt()

    # ------------------------------------------------------------------
    # Per-scene generation (7-call architecture)
    # ------------------------------------------------------------------

    # Scene-specific instructions injected into each call's user prompt
    _SCENE_INSTRUCTIONS: Dict[str, str] = {
        "GLOBAL": """SCENE TO WRITE: GLOBAL (MINIMUM 150 WORDS)
CRITICAL: This scene covers INTERNATIONAL/GLOBAL stories — events outside Sector 7G-Alpha
(outside the USA). If the items provided are primarily about US domestic affairs, select
the one with the strongest international dimension (other countries, international bodies,
foreign leaders). Do NOT pick a story that is purely about US internal politics or policy.

Cover the FULL WHO-WHAT-WHERE-WHY using only Qyr terminology.
Name every key individual with a character note (role, fatal flaw, fan appeal).
Cite real statistics, figures, or quotes from the article.
Name the country/region in Qyr terms (NOT "Sector 7G-Alpha" unless the US is genuinely
the main actor — name the foreign nation or region specifically).
Apply entropy framing throughout.
Include at least 2 Broadcast Metrics. End with a Qyr prediction phrased as certainty.""",

        "US_NEWS": """SCENE TO WRITE: US_NEWS (MINIMUM 150 WORDS)
CRITICAL: Report ONLY the story you selected. Do NOT blend facts from other items.
If the selected story is about Person A, report Person A — never substitute Person B.
The names, events, and facts must match the article exactly before Qyr translation.

Focus on Sector 7G-Alpha domestic events. Name the specific city, state, institution.
Name every person involved with a character note (use their REAL name, then translate).
Include real numbers, policy specifics, or statistics from the article.
Pattern recognition: "this is the Nth observed iteration of this failure mode."
Include at least 2 Broadcast Metrics. End with a probability assessment for next cycle.""",

        "US_POLITICS": """SCENE TO WRITE: US_POLITICS (MINIMUM 200 WORDS)
MAXIMUM RECURSIVE STUPIDITY ENERGY. Name every Recursive Stupidity Operator involved.
Quote or paraphrase what was actually said or done. Include Paper Faith amounts,
vote counts, or policy specifics from the article.
MANDATORY: Red-Scarf and Blue-Scarf operators described with identical Qyr contempt.
Profile politicians as beloved/despised recurring characters the audience bets on.
QYR FAN ENGAGEMENT REPORT: which faction's fan club is larger this cycle, what
merchandise is trending in Qyr viewing galleries, current betting pool total.
Include: Recursive Stupidity Index reading, Chortle Coefficient, Absurdity Index,
and Fan Council odds. This is the segment where the Qyr feel most validated.""",

        "WAR_SPORTS": """SCENE TO WRITE: WAR_SPORTS (MINIMUM 200 WORDS)
CRITICAL: Base this ENTIRELY on the real story from the selected article.
Use the REAL factions, nations, or parties named in the article as your "teams."
Do NOT invent fictional team names — translate the real names into Qyr equivalents.
(e.g. "Iran" → "Sector 7G-Theta", real commanders get Qyr character notes, etc.)

FULL SPORTS BROADCAST TREATMENT — this is the most popular segment.
Name the two real-world factions/nations as Kinetic Sport teams using Qyr terminology.
Pre-match roster note on key players named in the article (give them character notes).
Use real figures from the article as match stats (casualties, territory, troop numbers).
Narrate key plays from this cycle with colour commentary based on what actually happened.
Qyr fan club breakdown: which clubs back which team, current betting odds.
Post-match analysis and next-fixture prediction based on the article's context.
Include at least 2 Broadcast Metrics. Make it feel like a galactic sports broadcast.""",

        "FLUFF": """SCENE TO WRITE: FLUFF (MINIMUM 100 WORDS)
Adopt the tone of an alien anthropologist filing a field report on a strange specimen.
Name names, places, numbers — be specific about what the primates actually did.
Express bemused fascination, not human warmth. Never use the word "cute."
Note which aspect of the behaviour the Qyr find most confusing or delightful.
Include at least 1 Broadcast Metric (Chortle Coefficient preferred — usually high).
End with Anchor-Unit 72 quietly admitting they look forward to this segment every
cycle, which is deeply undignified and they are fully aware of it.""",

        "LOCAL_OZARKS": """SCENE TO WRITE: LOCAL_OZARKS (MINIMUM 120 WORDS)
This is the Micro-Sector 7G-Alpha-Ozark dispatch: hyperlocal primate activity within
the Ozark Mountain Range sub-colony (Springfield MO, Branson, Joplin, and surrounding area).

Name specific towns, roads, local institutions, and individuals (real names, then Qyr-translate).
Frame local events with the same clinical detachment as galactic news — a county commission
meeting carries the same cosmic irrelevance as a Senate vote; a high school football playoff
generates the same entropy as a planetary-scale conflict.
Note what the Qyr find unexpectedly charming about micro-regional primate behavior:
their fierce attachment to geographic identity, their astonishing speed at arguing about
zoning ordinances, their inexplicable devotion to local sporting teams.
If Branson is involved, apply MAXIMUM bemused fascination — the Qyr have designated it a
"Voluntary Entertainment Containment Zone" and monitor it with particular scientific interest.
Include at least 1 Broadcast Metric. End with a Qyr note that micro-sector monitoring
continues to yield disproportionate entropy density per square kilometre.""",

        "SPONSOR": """SCENE TO WRITE: SPONSOR (80-120 WORDS)
Anchor-Unit 72 is contractually obligated to deliver a sponsored message this cycle.
They do so with barely concealed contempt and the clinical fascination of a xenobiologist
studying a species that trades shiny objects for survival resources.

Pick ONE of the following human commercial archetypes to spoof (vary across broadcasts):
- Land ownership schemes: buy one square foot of a moon or asteroid, become a certified "Sector Lord"
- Subscription coffee with aggressive death/military branding (Death Wish, Black Rifle, etc.)
- VPN services ("protect your biological data transmissions from the 47 civilisations already monitoring you")
- "Nootropic" supplements promising cognitive enhancement to organic neural processors
- Online learning platforms promising complete skill mastery in 15 minutes per day
- Mattress companies with suspiciously evangelical customer testimonials and 100-night guarantees
- Meal kit delivery services that solve a problem primates created by forgetting how to cook
- Wealth-building apps that facilitate speculative Paper Faith redistribution among primates

Write as a genuine ad read that Anchor-Unit 72 delivers dutifully but clearly does not endorse. Include:
- The product name (invent a plausible-sounding human brand, e.g. "LunarClaim," "VaultShield VPN")
- The product "benefit" reframed in Qyr terminology
- A Qyr Suggestibility Index rating (0-100%) for how effectively this ad separates primates from Paper Faith
- One dry editorial aside from Anchor-Unit 72 before returning to the broadcast
- End with exactly: "This has been a paid transmission. The Qyr Interstellar Network assumes no responsibility for primate purchasing decisions." """,

        "INTRO": """SCENE TO WRITE: INTRO (4-6 sentences)
Open with today's entropy baseline reading AND the day's overall Chortle Coefficient.
Tease each of the 6 stories (GLOBAL, US_NEWS, LOCAL_OZARKS, US_POLITICS, WAR_SPORTS, FLUFF)
by their Qyr-translated title — like a sports pre-show hype reel.
Include one betting line for the day's most dramatic story.
Use a catchphrase. End with exactly: "Transmission initiating." """,

        "OUTRO": """SCENE TO WRITE: OUTRO (4-5 sentences)
Recite today's final entropy index reading (slightly higher than opening).
Call back to the day's most dramatic story with a one-line kicker.
Tease what the Qyr models predict for next cycle.
Close with the sign-off line verbatim.""",
    }

    def _build_scene_user_prompt(self, scene_id: str, items: List[NewsItem],
                                 scene_titles: Optional[Dict[str, str]] = None) -> str:
        """
        Build the user prompt for a single scene call.

        Args:
            scene_id: One of the 7 canonical scene IDs.
            items: News items for this category (INTRO/OUTRO use scene_titles instead).
            scene_titles: For INTRO/OUTRO — dict of scene_id → Qyr-translated title.
        """
        instructions = self._SCENE_INSTRUCTIONS.get(scene_id, f"Write scene: {scene_id}")
        lines = [instructions, ""]

        if scene_id in ("INTRO", "OUTRO", "SPONSOR"):
            # INTRO/OUTRO summarise the story scenes; SPONSOR is synthetic with no news input
            if scene_titles and scene_id in ("INTRO", "OUTRO"):
                lines.append("TODAY'S SIX STORIES (use these as your teasers):")
                for sid, title in scene_titles.items():
                    if sid not in ("INTRO", "OUTRO", "SPONSOR"):
                        lines.append(f"  • {sid}: {title}")
            lines.append("")
            lines.append("Write ONLY this scene. Start immediately with SCENE: " + scene_id)
        else:
            # Story scenes get the actual article content
            lines.append(f"INTELLIGENCE FEED — {scene_id}:")
            lines.append("")
            for i, item in enumerate(items, 1):
                lines.append(f"[{i}] TITLE: {item.title}")
                lines.append(f"    SOURCE: {item.source}")
                if item.url and self.scrape_articles:
                    full_text = self._scrape_article(item.url)
                    if full_text:
                        lines.append(f"    ARTICLE:\n{full_text}")
                    else:
                        lines.append(f"    SUMMARY: {item.summary[:500]}")
                else:
                    lines.append(f"    SUMMARY: {item.summary[:500]}")
                lines.append("")

            min_words = {"GLOBAL": 150, "US_NEWS": 150, "LOCAL_OZARKS": 120,
                         "US_POLITICS": 200, "WAR_SPORTS": 200, "FLUFF": 100}.get(scene_id, 150)
            lines.append("━━━ MANDATORY INSTRUCTIONS ━━━")
            lines.append(f"1. Pick EXACTLY ONE story from the {len(items)} item(s) above.")
            lines.append("2. Your first output line after SCENE: must be:")
            lines.append("   SELECTED: [number] — [exact original headline]")
            lines.append("3. Write the scene using ONLY facts, names, and figures from")
            lines.append("   that ONE selected article. DO NOT blend details from other")
            lines.append("   items. DO NOT invent events, names, or statistics not present")
            lines.append("   in the article. If the article says Person A was arrested,")
            lines.append("   report Person A — never substitute a different person.")
            lines.append("4. Translate all facts into Qyr terminology AFTER verifying them.")
            lines.append(f"5. The DIALOGUE block MUST be at least {min_words} words.")
            lines.append("   DO NOT stop early. Keep writing until you have covered the full")
            lines.append("   WHO, WHAT, WHERE, WHY, and Qyr prediction. Word count matters.")
            lines.append("   SHORT SCENES ARE A CRITICAL FAILURE.")
            lines.append("")
            lines.append("Write ONLY this scene. Start immediately with SCENE: " + scene_id)

        return "\n".join(lines)

    def _generate_scene(self, scene_id: str, items: List[NewsItem],
                        scene_titles: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        """
        Generate a single scene via one focused LLM call.

        Returns dict with keys: title, dialogue, image (parsed from prose output).
        """
        system = self._build_base_system_prompt()
        user = self._build_scene_user_prompt(scene_id, items, scene_titles)

        logger.info("Generating scene: %s (%d news items)", scene_id, len(items))
        raw = self._call_ollama(system, user, temperature=0.85, num_predict=4000, num_ctx=16384)
        logger.info("Scene %s: %d chars / %d words generated",
                    scene_id, len(raw), len(raw.split()))

        # Parse the single-scene prose output
        parsed = self._parse_prose_scenes(raw)
        if scene_id in parsed:
            return parsed[scene_id]

        # Fallback: if parser missed it, try to extract dialogue directly
        logger.warning("Parser missed scene_id %s in output, attempting direct extraction", scene_id)
        # Strip the SCENE: header line and return everything as dialogue
        dialogue = re.sub(r'^SCENE:\s*\S+\s*\n?', '', raw, flags=re.IGNORECASE).strip()
        # Extract title — use first non-empty TITLE: line.
        # Use [ \t]* not \s* to avoid consuming the newline and slurping the next line.
        title = f"Entropy Dispatch: {scene_id}"
        for tm in re.finditer(r'^TITLE:[ \t]*(.*)$', dialogue, re.MULTILINE | re.IGNORECASE):
            candidate = tm.group(1).strip().strip('"\'')
            if candidate:
                title = candidate
                break
        dialogue = re.sub(r'^TITLE:.*$\n?', '', dialogue, flags=re.MULTILINE | re.IGNORECASE)
        dialogue = re.sub(r'^DIALOGUE:\s*\n?', '', dialogue, flags=re.MULTILINE | re.IGNORECASE)
        dialogue = re.sub(r'^SELECTED:\s*\[?\d+\]?[^\n]*\n?', '', dialogue,
                          flags=re.MULTILINE | re.IGNORECASE)
        # Strip speaker labels
        dialogue = re.sub(
            r'^(?:Anchor[-\s]?Unit\s*72|Announcer|Colour\s+Commentator|Correspondent):\s*',
            '', dialogue, flags=re.MULTILINE | re.IGNORECASE
        )
        # Strip bare section headers
        dialogue = re.sub(
            r'^(?:POLITICS|US_POLITICS|US_NEWS|GLOBAL|WAR_SPORTS|FLUFF|INTRO|OUTRO)\s*$\n?',
            '', dialogue, flags=re.MULTILINE
        )
        # Strip parenthetical real-world names
        dialogue = re.sub(
            r'\s*\((?:Israel|Palestine|Gaza|Lebanon|Iran|Russia|Ukraine|China|USA?|UK'
            r'|Germany|France|Italy|Poland|Turkey|Syria|Yemen|Iraq|Afghanistan'
            r'|Saudi Arabia|Egypt|Libya|Sudan|Venezuela|Mexico|Brazil|India|Pakistan'
            r'|North Korea|South Korea|Japan|Taiwan|Belarus|Serbia|Kosovo'
            r'|United States|United Kingdom|European Union)\)',
            '', dialogue, flags=re.IGNORECASE
        )
        dialogue = re.sub(r'\nIMAGE:.*$', '', dialogue, flags=re.DOTALL | re.IGNORECASE).strip()
        image_match = re.search(r'^IMAGE:\s*(.+)$', raw, re.MULTILINE | re.IGNORECASE)
        image = image_match.group(1).strip() if image_match else ""
        return {"title": title, "dialogue": dialogue, "image": image}

    @staticmethod
    def _parse_prose_scenes(prose_script: str) -> Dict[str, Dict[str, str]]:
        """
        Pre-parse Stage 1 prose output into a dict keyed by scene_id.

        Expected format per scene:
            SCENE: <SCENE_ID>
            TITLE: <title text>
            DIALOGUE:
            <dialogue block>
            IMAGE: <image note>
            ---

        Returns dict: { "INTRO": {"title": ..., "dialogue": ..., "image": ...}, ... }
        """
        CANONICAL = ["INTRO", "GLOBAL", "US_NEWS", "LOCAL_OZARKS",
                     "US_POLITICS", "WAR_SPORTS", "SPONSOR", "FLUFF", "OUTRO"]
        scenes: Dict[str, Dict[str, str]] = {}

        # Split on scene markers
        # Pattern: start of SCENE: XXX lines
        blocks = re.split(r'\n?SCENE:\s*', prose_script, flags=re.IGNORECASE)

        for block in blocks:
            block = block.strip()
            if not block:
                continue

            # First line is the scene_id
            lines = block.split('\n', 1)
            scene_id = lines[0].strip().upper()
            if scene_id not in CANONICAL:
                continue

            body = lines[1] if len(lines) > 1 else ""

            # Extract TITLE — look for a non-empty TITLE: line first.
            # The model sometimes writes "TITLE:" with no content, or puts SELECTED: before it.
            # Use [ \t]* (not \s*) so we don't accidentally consume the newline and slurp
            # the next line's content into the title match.
            title = f"Scene: {scene_id}"  # default
            for title_m in re.finditer(r'^TITLE:[ \t]*(.*)$', body, re.MULTILINE | re.IGNORECASE):
                candidate = title_m.group(1).strip().strip('"\'')
                if candidate:  # skip blank TITLE: lines
                    title = candidate
                    break

            # Extract DIALOGUE block: from DIALOGUE: to the LAST IMAGE: or --- marker.
            # We use the last occurrence so that any mid-dialogue "Image:" lines the model
            # sneaks in don't prematurely terminate the extraction.
            dialogue_start = re.search(r'DIALOGUE:\s*\n', body, re.IGNORECASE)
            if dialogue_start:
                raw_after_dialogue = body[dialogue_start.end():]
                # Find the final IMAGE: or --- that terminates the scene
                # Try last IMAGE: first, then last ---
                last_image = None
                for m in re.finditer(r'\nIMAGE:\s*', raw_after_dialogue, re.IGNORECASE):
                    last_image = m
                last_sep = None
                for m in re.finditer(r'\n---', raw_after_dialogue):
                    last_sep = m
                # Use whichever terminator comes first at the end of the block
                terminators = [m for m in [last_image, last_sep] if m is not None]
                if terminators:
                    end = min(t.start() for t in terminators)
                    dialogue = raw_after_dialogue[:end].strip()
                else:
                    dialogue = raw_after_dialogue.strip()
            else:
                dialogue = body.strip()

            # ── Dialogue cleanup: strip artefacts that must never be spoken ──
            # 0. Any TITLE: lines that leaked into the dialogue block (e.g. blank TITLE:)
            dialogue = re.sub(r'^TITLE:[ \t]*[^\n]*\n?', '', dialogue,
                              flags=re.MULTILINE | re.IGNORECASE)
            # 1. SELECTED: commitment lines (anywhere in the block)
            dialogue = re.sub(r'^SELECTED:\s*\[?\d+\]?[^\n]*\n?', '', dialogue,
                              flags=re.MULTILINE | re.IGNORECASE)
            # 2. Any stray Image: / IMAGE: lines the model wrote inside the dialogue block
            dialogue = re.sub(r'^Image(?:_focus)?:\s*[^\n]*\n?', '', dialogue,
                              flags=re.MULTILINE | re.IGNORECASE)
            # 3. Sign-off line if model put it in the wrong scene
            dialogue = re.sub(
                r'\n?This has been your Entropy Stream\.?[^\n]*', '',
                dialogue, flags=re.IGNORECASE
            )
            # 4. Speaker labels — strip the label, keep the content that follows
            #    Covers: "Anchor-Unit 72:", "Announcer:", "Colour Commentator:",
            #            "Anchor Unit 72:", "Correspondent:" etc.
            dialogue = re.sub(
                r'^(?:Anchor[-\s]?Unit\s*72|Announcer|Colour\s+Commentator|Correspondent):\s*',
                '', dialogue, flags=re.MULTILINE | re.IGNORECASE
            )
            # 5. Bare section headers the model sometimes writes on their own line
            #    e.g. "POLITICS", "US_NEWS", "GLOBAL", "WAR_SPORTS", "FLUFF"
            dialogue = re.sub(
                r'^(?:POLITICS|US_POLITICS|US_NEWS|LOCAL_OZARKS|GLOBAL|WAR_SPORTS|SPONSOR|FLUFF|INTRO|OUTRO)\s*$\n?',
                '', dialogue, flags=re.MULTILINE
            )
            # 6. Parenthetical real-world names after Qyr sector designations
            #    e.g. "Sector 7G-Gamma (Israel)" → "Sector 7G-Gamma"
            #    Also catches standalone parenthetical country/nation names
            dialogue = re.sub(
                r'\s*\((?:Israel|Palestine|Gaza|Lebanon|Iran|Russia|Ukraine|China|USA?|UK'
                r'|Germany|France|Italy|Poland|Turkey|Syria|Yemen|Iraq|Afghanistan'
                r'|Saudi Arabia|Egypt|Libya|Sudan|Venezuela|Mexico|Brazil|India|Pakistan'
                r'|North Korea|South Korea|Japan|Taiwan|Belarus|Serbia|Kosovo'
                r'|United States|United Kingdom|European Union)\)',
                '', dialogue, flags=re.IGNORECASE
            )
            dialogue = dialogue.strip()

            # Extract IMAGE — use the LAST IMAGE: line in the block so that any stray
            # "Image:" the model writes inside the dialogue doesn't shadow the real one.
            image_matches = re.findall(r'^IMAGE:\s*(.+)$', body, re.MULTILINE | re.IGNORECASE)
            image = image_matches[-1].strip() if image_matches else ""
            if image in ("---", "-", ""):
                image = ""

            scenes[scene_id] = {"title": title, "dialogue": dialogue, "image": image}

        return scenes

    def _build_json_formatter_prompt(self, prose_script: str,
                                     categorized_news: Dict[str, List["NewsItem"]]) -> tuple[str, str]:
        """
        Stage 2: Convert the prose script into the required JSON structure.

        Pre-parses the prose into scene blocks and injects the actual dialogue
        text directly into the JSON template — the model just needs to fill in
        image_focus fields and escape correctly. This prevents the model from
        regenerating content instead of copying it.
        """
        system = (
            "You are a JSON formatter. Your ONLY job is to assemble the provided text fragments "
            "into a valid JSON object with no modifications whatsoever. "
            "The anchor_dialogue for each scene is already written — copy it VERBATIM, character-for-character. "
            "Do NOT paraphrase, summarise, shorten, expand, or alter any dialogue text in any way. "
            "Do NOT replace alien terminology. Do NOT 'improve' anything. "
            "Your creative contribution is ONLY the image_focus field — one specific retro sci-fi graphic description per scene. "
            "Every other field is a direct copy. Output ONLY valid JSON. No markdown fences. No commentary."
        )

        # Pre-parse Stage 1 output into scene blocks
        parsed = self._parse_prose_scenes(prose_script)

        CANONICAL = ["INTRO", "GLOBAL", "US_NEWS", "LOCAL_OZARKS",
                     "US_POLITICS", "WAR_SPORTS", "SPONSOR", "FLUFF", "OUTRO"]

        # Build image_focus context hints from news headlines
        image_hints = {}
        for cat, items in categorized_news.items():
            if items:
                image_hints[cat] = items[0].title

        # If we successfully parsed scenes, build a pre-filled JSON template
        # where all dialogue is already injected — the model just needs to handle escaping
        # and write the image_focus fields.
        if len(parsed) >= 6:
            # Build the pre-filled scene list showing actual dialogue
            scene_lines = []
            for sid in CANONICAL:
                s = parsed.get(sid, {})
                title = s.get("title", f"Entropy Dispatch: {sid}")
                dialogue = s.get("dialogue", f"[Scene {sid} dialogue]")
                image_hint = s.get("image", image_hints.get(sid, ""))

                # Escape backslashes and double-quotes in the dialogue for safe injection
                escaped_dialogue = dialogue.replace("\\", "\\\\").replace('"', '\\"')
                escaped_title = title.replace("\\", "\\\\").replace('"', '\\"')
                escaped_hint = image_hint.replace("\\", "\\\\").replace('"', '\\"')

                scene_lines.append(
                    f'  {{"scene_id": "{sid}", "scene_title": "{escaped_title}", '
                    f'"anchor_dialogue": "{escaped_dialogue}", '
                    f'"stage_direction": "Clinical alien broadcast aesthetic", '
                    f'"image_focus": "[WRITE: describe the EXACT real-world subject of this story '
                    f'as shown in anchor_dialogue above — name who/what/where first, Qyr framing second. '
                    f'Hint: {escaped_hint[:300]}]"}}'
                )

            scenes_block = ",\n".join(scene_lines)

            user = f"""Below is a nearly-complete JSON object. Your ONLY task:
1. Replace each image_focus placeholder ("[WRITE: ...]") with one specific retro sci-fi cel-animation graphic description for that scene.
2. Ensure the JSON is valid (properly escaped strings, no trailing commas).
3. Do NOT change anything else. The anchor_dialogue text is final — copy it exactly.

Return ONLY the completed JSON object. No markdown, no commentary.

{{
  "broadcast_title": "[WRITE: a darkly witty entropy-themed broadcast title for today]",
  "scenes": [
{scenes_block}
  ]
}}"""

        else:
            # Fallback: fewer scenes parsed, give the full prose and ask for extraction
            logger.warning(
                "Only %d scenes pre-parsed from prose (%d chars) — falling back to full-script extraction.",
                len(parsed), len(prose_script)
            )
            news_summary = "\n".join(
                f"{cat}: {items[0].title}" for cat, items in categorized_news.items() if items
            )

            user = f"""Convert this broadcast script into JSON. Copy all dialogue VERBATIM.

SCRIPT:
{prose_script}

NEWS TOPICS (for image_focus hints only):
{news_summary}

Return ONLY valid JSON with exactly 9 scenes in this order:
INTRO, GLOBAL, US_NEWS, LOCAL_OZARKS, US_POLITICS, WAR_SPORTS, SPONSOR, FLUFF, OUTRO

{{
  "broadcast_title": "...",
  "scenes": [
    {{"scene_id": "INTRO", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}},
    {{"scene_id": "GLOBAL", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}},
    {{"scene_id": "US_NEWS", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}},
    {{"scene_id": "LOCAL_OZARKS", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}},
    {{"scene_id": "US_POLITICS", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}},
    {{"scene_id": "WAR_SPORTS", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}},
    {{"scene_id": "SPONSOR", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}},
    {{"scene_id": "FLUFF", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}},
    {{"scene_id": "OUTRO", "scene_title": "...", "anchor_dialogue": "...", "stage_direction": "...", "image_focus": "..."}}
  ]
}}"""

        return system, user

    @staticmethod
    def _sanitize_for_json(text: str) -> str:
        """
        Normalize common LLM output issues that break JSON parsing.

        LLMs often use typographic curly quotes (\u201c / \u201d) as quotation
        marks *within* dialogue text. When this text is placed inside a JSON
        string value, the curly quotes appear as literal characters and are
        harmless — UNLESS the LLM has used them as the outer delimiters of
        a JSON string value, which breaks the JSON structure.

        Strategy:
        - Curly quote pairs that wrap a JSON string value
          (i.e. appear right after `: ` or `,\n`) are replaced with
          escaped straight quotes `\"` so they become quoted speech inside
          the string, not structural JSON delimiters.
        - Standalone curly quotes mid-string become escaped \" too.
        - Curly apostrophes → straight apostrophe.
        - Zero-width characters stripped.
        """
        # Replace curly double quotes with escaped straight quotes.
        # Inside a JSON string value, a literal " must be \".
        # Whether curly quotes are structural (wrapping the value) or
        # decorative (quotation marks in the text), replacing with \"
        # is correct in both cases — the JSON parser will see \" as
        # an escaped quote inside the string.
        text = text.replace("\u201c", '\\"').replace("\u201d", '\\"')
        # Curly single quotes / apostrophes → straight apostrophe (safe inside JSON strings)
        text = text.replace("\u2018", "'").replace("\u2019", "'")
        # Zero-width characters
        text = text.replace("\u200b", "").replace("\ufeff", "")
        return text

    @staticmethod
    def _extract_json(raw: str) -> dict:
        """
        Extract a JSON object from the LLM response.

        Handles cases where the model:
        - Wraps output in markdown fences
        - Uses typographic curly quotes inside JSON strings
        - Adds preamble text before or after the JSON block
        """
        # Sanitize smart quotes first — this is the most common failure mode
        raw = QyrTranslator._sanitize_for_json(raw)

        # Try direct parse first.
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass

        # Strip markdown code fences.
        cleaned = re.sub(r"```(?:json)?\s*", "", raw)
        cleaned = cleaned.strip().rstrip("`")
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass

        # Last resort: find the first { ... } block.
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        # Log the full raw response to help diagnose truncation issues.
        logger.error(
            "JSON extraction failed. Full raw LLM response (%d chars):\n%s",
            len(raw), raw
        )
        raise ValueError(
            f"Could not extract valid JSON from LLM response "
            f"({len(raw)} chars). Response may be truncated — try increasing "
            f"num_predict. First 500 chars:\n{raw[:500]}"
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def translate(self, news_items: List[NewsItem]) -> BroadcastScript:
        """
        Translate a list of NewsItem objects into a full BroadcastScript.

        Raises ValueError if the LLM does not return parseable JSON or
        if the response does not contain exactly 9 scenes.
        """
        if len(news_items) < 5:
            raise ValueError("Need at least 5 news items for a 9-scene broadcast.")

        system_prompt = self._build_system_prompt()
        user_prompt = self._build_user_prompt(news_items)

        logger.debug("User prompt length: %d chars", len(user_prompt))

        raw_response = self._call_ollama(system_prompt, user_prompt)

        logger.debug("Raw LLM response:\n%s", raw_response)
        data = self._extract_json(raw_response)

        # Validate structure — with deduplication recovery.
        CANONICAL_SCENE_IDS = ["INTRO", "GLOBAL", "US_NEWS", "LOCAL_OZARKS",
                                "US_POLITICS", "WAR_SPORTS", "SPONSOR", "FLUFF", "OUTRO"]
        raw_scenes = data.get("scenes", [])
        if len(raw_scenes) != 9:
            logger.warning("Got %d scenes — filtering to canonical 9.", len(raw_scenes))
            seen = {}
            for s in raw_scenes:
                sid = s.get("scene_id", "")
                if sid in CANONICAL_SCENE_IDS and sid not in seen:
                    seen[sid] = s
            raw_scenes = [seen[sid] for sid in CANONICAL_SCENE_IDS if sid in seen]
        if len(raw_scenes) != 9:
            raise ValueError(f"Expected 9 scenes, got {len(raw_scenes)} after recovery.")

        scenes = [
            Scene(
                scene_id=s["scene_id"],
                scene_title=s["scene_title"],
                anchor_dialogue=s["anchor_dialogue"],
                stage_direction=s.get("stage_direction", ""),
                image_focus=s.get("image_focus", ""),
            )
            for s in raw_scenes
        ]

        return BroadcastScript(
            broadcast_title=data.get("broadcast_title", "Untitled Entropy Stream"),
            scenes=scenes,
            raw_news=[item.to_dict() for item in news_items],
        )

    def translate_categorized(self, categorized_news: Dict[str, List[NewsItem]]) -> BroadcastScript:
        """
        Translate categorized news into a full BroadcastScript.

        Uses a 7-call per-scene architecture:
          • One focused LLM call per scene — each call gets only its own category's
            news and scene-specific instructions, with a dedicated output budget.
          • Story scenes (GLOBAL, US_NEWS, US_POLITICS, WAR_SPORTS, FLUFF) generated first.
          • INTRO generated with the 5 story titles as teasers.
          • OUTRO generated last with a full summary context.
          • Stage 2: tiny plain-text call for broadcast_title + image_focus lines only.
          • BroadcastScript assembled directly in Python — no JSON parsing needed.

        This approach eliminates context overflow — each call is ~3-4K tokens input
        with a full 4K token output budget, vs one 16K-token input that left no
        room for generation.

        Args:
            categorized_news: Dict mapping category to list of NewsItem.

        Returns:
            BroadcastScript with 7 scenes.
        """
        STORY_SCENES = ["GLOBAL", "US_NEWS", "LOCAL_OZARKS", "US_POLITICS", "WAR_SPORTS", "FLUFF"]
        CANONICAL_SCENE_IDS = ["INTRO", "GLOBAL", "US_NEWS", "LOCAL_OZARKS",
                                "US_POLITICS", "WAR_SPORTS", "SPONSOR", "FLUFF", "OUTRO"]

        total_items = sum(len(items) for items in categorized_news.values())
        if total_items < 5:
            raise ValueError(f"Need at least 5 news items, got {total_items}.")

        parsed_scenes: Dict[str, Dict[str, str]] = {}
        total_words = 0

        # --- Stage 1a-1f: Generate the 6 story scenes ---
        print("  [Qyr] Generating 9 scenes (1 focused LLM call each)...")
        for scene_num, scene_id in enumerate(STORY_SCENES, 1):
            items = categorized_news.get(scene_id, [])
            if not items:
                logger.warning("No news items for scene %s — using placeholder.", scene_id)
                parsed_scenes[scene_id] = {
                    "title": f"Entropy Dispatch: {scene_id}",
                    "dialogue": f"[No intelligence received for {scene_id} this cycle. "
                                f"Models predict this gap will persist. "
                                f"Chortle Coefficient: 2.1. Predictability index: 100%.]",
                    "image": f"Static interference on the {scene_id} channel feed."
                }
                continue

            print(f"  [Qyr] Scene {scene_num}/9 — {scene_id}...")
            scene_data = self._generate_scene(scene_id, items)
            parsed_scenes[scene_id] = scene_data
            words = len(scene_data.get("dialogue", "").split())
            total_words += words
            logger.info("Scene %s done: %d words, title: %s",
                        scene_id, words, scene_data.get("title", ""))

        # --- Stage 1g: Generate INTRO using the 6 story titles ---
        scene_titles = {sid: parsed_scenes[sid].get("title", sid)
                        for sid in STORY_SCENES if sid in parsed_scenes}
        print("  [Qyr] Scene 7/9 — INTRO...")
        intro_data = self._generate_scene("INTRO", [], scene_titles=scene_titles)
        parsed_scenes["INTRO"] = intro_data
        total_words += len(intro_data.get("dialogue", "").split())

        # --- Stage 1h: Generate OUTRO using the story titles ---
        print("  [Qyr] Scene 8/9 — OUTRO...")
        outro_data = self._generate_scene("OUTRO", [], scene_titles=scene_titles)
        parsed_scenes["OUTRO"] = outro_data
        total_words += len(outro_data.get("dialogue", "").split())

        # --- Stage 1i: Generate SPONSOR (pure LLM — no news input) ---
        print("  [Qyr] Scene 9/9 — SPONSOR...")
        sponsor_data = self._generate_scene("SPONSOR", [])
        parsed_scenes["SPONSOR"] = sponsor_data
        total_words += len(sponsor_data.get("dialogue", "").split())

        print(f"  [Qyr] All 9 scenes generated — {total_words} total words.")
        logger.info("All scenes generated: %d words across 9 scenes: %s",
                    total_words, list(parsed_scenes.keys()))

        # --- Stage 2: Generate broadcast_title + image_focus lines (tiny call) ---
        # The dialogue is already done and stored in parsed_scenes. We only need the
        # LLM to produce: one broadcast_title line + one image_focus line per scene.
        # This is a ~200-token output — no JSON, no risk of truncation.
        print("  [Qyr] Stage 2 — Generating titles and image descriptions...")
        broadcast_title, image_focuses = self._generate_titles_and_images(
            parsed_scenes, CANONICAL_SCENE_IDS
        )

        # --- Assemble BroadcastScript directly in Python — no JSON parsing needed ---
        scenes = [
            Scene(
                scene_id=sid,
                scene_title=parsed_scenes.get(sid, {}).get("title", f"Entropy Dispatch: {sid}"),
                anchor_dialogue=parsed_scenes.get(sid, {}).get("dialogue", ""),
                stage_direction="Clinical alien broadcast aesthetic.",
                image_focus=image_focuses.get(sid, parsed_scenes.get(sid, {}).get("image", "")),
            )
            for sid in CANONICAL_SCENE_IDS
        ]

        all_items = [item for items in categorized_news.values() for item in items]
        return BroadcastScript(
            broadcast_title=broadcast_title,
            scenes=scenes,
            raw_news=[item.to_dict() for item in all_items],
        )

    def _generate_titles_and_images(
        self,
        parsed_scenes: Dict[str, Dict[str, str]],
        canonical_ids: List[str],
    ) -> tuple[str, Dict[str, str]]:
        """
        Tiny Stage 2 call: ask the LLM to write only the broadcast_title and
        one image_focus line per scene. Plain text output, no JSON.

        Returns:
            (broadcast_title, {scene_id: image_focus_text})
        """
        def _dialogue_excerpt(scene_id: str, max_chars: int = 450) -> str:
            """Return a trimmed excerpt of the scene's dialogue at a sentence boundary."""
            text = parsed_scenes.get(scene_id, {}).get("dialogue", "").strip()
            if not text or len(text) <= max_chars:
                return text
            truncated = text[:max_chars]
            last_period = truncated.rfind(".")
            return (truncated[:last_period + 1] if last_period > 50 else truncated).strip()

        # Story scenes get full dialogue so the LLM can reference specific names,
        # places, and events. Structural scenes (INTRO, SPONSOR, OUTRO) stay short.
        STORY_SCENES = {"GLOBAL", "US_NEWS", "LOCAL_OZARKS", "US_POLITICS", "WAR_SPORTS", "FLUFF"}
        scene_context_lines = []
        for sid in canonical_ids:
            title = parsed_scenes.get(sid, {}).get("title", sid)
            max_chars = 9999 if sid in STORY_SCENES else 300
            excerpt = _dialogue_excerpt(sid, max_chars=max_chars)
            if excerpt:
                scene_context_lines.append(f"  {sid} [{title}]:\n    \"{excerpt}\"")
            else:
                scene_context_lines.append(f"  {sid}: {title}")
        scene_context = "\n".join(scene_context_lines)

        system = (
            "You are a visual director for the Qyr Interstellar Network. "
            "Your ONLY job is to write image descriptions that show the ACTUAL, SPECIFIC subject "
            "of each story as seen through the Qyr alien observational lens. "
            "Read each scene's dialogue carefully — the specific people, places, events, and "
            "objects named in the dialogue are what MUST appear in your image description. "
            "Name the real-world subject as the FIRST words of your description. "
            "Examples: 'U.S. soldiers patrolling a jungle', 'Donald Trump signing a document', "
            "'flooded neighborhood streets', 'two NHL hockey teams on ice'. "
            "FORBIDDEN: Do NOT start with or lead with: 'alien broadcast panel', 'Qyr data readout', "
            "'sci-fi graphic', 'broadcast overlay', 'holographic display', 'transmission screen', "
            "'interstellar broadcast', 'Qyr network'. These phrases are added automatically — "
            "using them as the primary description produces a useless generic image. "
            "Qyr alien framing may be added AFTER the real-world subject, not instead of it. "
            "Art style (illustration, animation, color) is handled separately — do NOT mention it. "
            "Output ONLY the requested lines. No preamble, no explanation, no JSON."
        )

        user = f"""Today's broadcast covers these 9 scenes. Read each dialogue carefully before writing image descriptions:

{scene_context}

Write the following — each on its own line, in order:

LINE 1:  TITLE: [A darkly witty entropy-themed broadcast title for today's full show]
LINE 2:  IMG_INTRO: [QIN network logo with entropy dial gauges and alien glyph teasers of today's stories]
LINE 3:  IMG_GLOBAL: [READ the GLOBAL dialogue above. Name the EXACT people, country, or event being reported. Start with the real-world subject (e.g. "Sudanese civilians fleeing el-Fasher" or "Israeli airstrikes over Gaza"). Add Qyr framing after. Two sentences max.]
LINE 4:  IMG_US_NEWS: [READ the US_NEWS dialogue above. Name the specific American city, institution, person, or event. Start with the real-world subject. Qyr framing after. Two sentences max.]
LINE 5:  IMG_LOCAL_OZARKS: [READ the LOCAL_OZARKS dialogue above. Name the specific Ozark location, person, or event. Start with the real-world subject. Qyr framing after. Two sentences max.]
LINE 6:  IMG_US_POLITICS: [READ the US_POLITICS dialogue above. Name the specific politician, legislation, vote, or political event. Start with the real-world subject. Qyr framing after. Two sentences max.]
LINE 7:  IMG_WAR_SPORTS: [READ the WAR_SPORTS dialogue above. Name the specific conflict zone/factions OR sport/teams. Start with the real-world subject. Qyr sports broadcast framing after. Two sentences max.]
LINE 8:  IMG_SPONSOR: [Alien infomercial: the specific sponsored product glowing on alien pedestal, Paper Faith currency symbols, blinking SPONSORED TRANSMISSION indicator]
LINE 9:  IMG_FLUFF: [READ the FLUFF dialogue above. Name the exact creature, person, or human-interest subject. Start with the real-world subject. Qyr bemused framing after. Two sentences max.]
LINE 10: IMG_OUTRO: [QIN broadcast sign-off: alien network logo, TRANSMISSION ENDED indicator, starfield through porthole window]

Rules:
- EVERY IMG_ story line MUST start with the specific real-world subject named in the dialogue
- Qyr alien framing is SECONDARY — added after the real subject is established
- FORBIDDEN first words: "alien", "Qyr", "holographic", "interstellar", "broadcast", "sci-fi"
- NO art style or illustration style direction — handled separately
- One label per line, starting with the label"""

        raw = self._call_ollama(system, user, temperature=0.7, num_predict=2000, num_ctx=8192)
        logger.debug("Titles/images response:\n%s", raw)

        # Parse line-by-line
        broadcast_title = "Entropy Stream: Daily Filing"
        image_focuses: Dict[str, str] = {}

        label_to_scene = {
            "IMG_INTRO":         "INTRO",
            "IMG_GLOBAL":        "GLOBAL",
            "IMG_US_NEWS":       "US_NEWS",
            "IMG_LOCAL_OZARKS":  "LOCAL_OZARKS",
            "IMG_US_POLITICS":   "US_POLITICS",
            "IMG_WAR_SPORTS":    "WAR_SPORTS",
            "IMG_SPONSOR":       "SPONSOR",
            "IMG_FLUFF":         "FLUFF",
            "IMG_OUTRO":         "OUTRO",
        }

        for line in raw.splitlines():
            line = line.strip()
            if line.upper().startswith("TITLE:"):
                broadcast_title = line[6:].strip().strip('"')
            else:
                for label, scene_id in label_to_scene.items():
                    if line.upper().startswith(label + ":"):
                        image_focuses[scene_id] = line[len(label)+1:].strip().strip('"')
                        break

        # Fill any missing image_focuses from the parsed IMAGE: lines
        for sid in canonical_ids:
            if sid not in image_focuses:
                image_focuses[sid] = parsed_scenes.get(sid, {}).get("image", "")

        logger.info("Broadcast title: %s", broadcast_title)
        return broadcast_title, image_focuses
