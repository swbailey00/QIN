"""
script_editor.py — Post-translation script quality editor for QIN Pipeline.

Applies two cleanup phases to the BroadcastScript after LLM generation and
before visual prompts / TTS export:

  Phase 1 (regex)  — removes stage directions, stray speaker labels, and
                     parenthetical cues not caught by the translator's parser.
  Phase 2 (LLM)   — checks cross-scene repetition and Qyr terminology
                     consistency, corrects only what is needed.

The existing _parse_prose_scenes() in qyr_translator.py already strips:
  SELECTED:, IMAGE:, sign-off lines, speaker labels for Anchor-Unit 72,
  Announcer, Colour Commentator, Correspondent.
This module catches what remains after that first pass.
"""

from __future__ import annotations

import logging
import re
from typing import Dict, Optional, Tuple

import requests

from .qyr_translator import BroadcastScript, Scene

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Phase 1 — Regex patterns
# ---------------------------------------------------------------------------

# Stage directions in square brackets: [anchor pauses] [dramatic sting]
_RE_SQUARE_BRACKETS = re.compile(r"\[.*?\]", re.DOTALL)

# Actions wrapped in asterisks: *pauses dramatically*
_RE_ASTERISK_ACTIONS = re.compile(r"\*[^*\n]+\*")

# Known parenthetical stage direction keywords
_STAGE_DIRECTION_WORDS = {
    "pause", "pauses", "beat", "beats", "dramatically", "solemnly",
    "gravely", "wryly", "dryly", "quietly", "whispers", "sighs",
    "laughs", "chuckles", "smirks", "sneers", "leans in", "leans forward",
    "gestures", "gesturing", "turns to camera", "to camera",
    "looking at camera", "dramatic music", "music sting", "sfx",
    "sound effect", "transition", "cut to", "fade out", "fade in",
    "voice over", "voice-over",
}
_STAGE_PARENS_PATTERN = "|".join(
    re.escape(w) for w in sorted(_STAGE_DIRECTION_WORDS, key=len, reverse=True)
)
_RE_STAGE_PARENS = re.compile(
    r"\(\s*(?:" + _STAGE_PARENS_PATTERN + r")\s*\)",
    re.IGNORECASE,
)

# Speaker labels at the start of a line — catches labels NOT in the
# translator's existing regex (ANCHOR:, HOST:, NARRATOR:, UNIT-72:, etc.)
_RE_SPEAKER_LABELS = re.compile(
    r"^(?:ANCHOR|HOST|NARRATOR|UNIT[-\s]?72|QYR\s*ANCHOR|QYR_ANCHOR"
    r"|VOICE[-\s]?OVER|V\.O\.|REPORTER|CORRESPONDENT\s+\w+):\s*",
    re.MULTILINE | re.IGNORECASE,
)

# Collapse 3+ consecutive newlines → 2
_RE_MULTI_BLANK = re.compile(r"\n{3,}")

# Canonical scene IDs for parsing LLM responses
_CANONICAL_IDS = frozenset({
    "INTRO", "GLOBAL", "US_NEWS", "LOCAL_OZARKS",
    "US_POLITICS", "WAR_SPORTS", "SPONSOR", "FLUFF", "OUTRO",
})


# ---------------------------------------------------------------------------
# ScriptEditor
# ---------------------------------------------------------------------------

class ScriptEditor:
    """
    Post-translation script quality editor.

    Ensures the broadcast script meets quality standards before TTS:
      - Single anchor voice (no character switching or attribution labels)
      - No stage directions bleeding into dialogue
      - No cross-scene story repetition
      - Consistent Qyr terminology per the lore almanac
    """

    def __init__(self, ollama_url: str, model: str, lore: dict) -> None:
        self.ollama_url = ollama_url
        self.model = model
        self.lore = lore

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def edit_script(self, script: BroadcastScript) -> Tuple[BroadcastScript, int]:
        """
        Apply both editor phases to the script in-place.

        Returns:
            (edited_script, total_change_count)
        """
        total_changes = 0

        # Phase 1: fast rule-based cleanup
        script, phase1 = self._cleanup_dialogue(script)
        total_changes += phase1
        logger.info("Editor Phase 1 (regex): %d scene(s) cleaned", phase1)

        # Phase 2: LLM cross-scene review (graceful on failure)
        try:
            script, phase2 = self._llm_editorial_review(script)
            total_changes += phase2
            logger.info("Editor Phase 2 (LLM): %d scene(s) revised", phase2)
        except Exception as exc:
            logger.warning(
                "Editor Phase 2 (LLM) failed — skipping: %s", exc
            )

        return script, total_changes

    # ------------------------------------------------------------------
    # Phase 1 — Rule-based cleanup
    # ------------------------------------------------------------------

    def _cleanup_dialogue(
        self, script: BroadcastScript
    ) -> Tuple[BroadcastScript, int]:
        """Strip stage directions, speaker labels, and parenthetical cues."""
        changes = 0
        for scene in script.scenes:
            original = scene.anchor_dialogue
            cleaned = original

            # Remove [stage direction blocks]
            cleaned = _RE_SQUARE_BRACKETS.sub("", cleaned)

            # Remove *action cues*
            cleaned = _RE_ASTERISK_ACTIONS.sub("", cleaned)

            # Remove known parenthetical stage directions
            cleaned = _RE_STAGE_PARENS.sub("", cleaned)

            # Strip stray speaker labels at line starts
            cleaned = _RE_SPEAKER_LABELS.sub("", cleaned)

            # Normalize whitespace
            cleaned = _RE_MULTI_BLANK.sub("\n\n", cleaned).strip()

            if cleaned != original:
                scene.anchor_dialogue = cleaned
                changes += 1
                logger.debug("Phase1 cleaned %s", scene.scene_id)

        return script, changes

    # ------------------------------------------------------------------
    # Phase 2 — LLM editorial review
    # ------------------------------------------------------------------

    def _llm_editorial_review(
        self, script: BroadcastScript
    ) -> Tuple[BroadcastScript, int]:
        """
        Single Ollama call to check cross-scene repetition and terminology.
        Only updates scenes where the LLM actually changed the dialogue.
        """
        # Build compact terminology reference (first 40 entries as sample)
        terminology = self.lore.get("terminology", {})
        term_lines = [f"  {k} → {v}" for k, v in list(terminology.items())[:40]]
        term_ref = "\n".join(term_lines)

        anchor = self.lore.get("anchor_unit_72", {})
        anchor_name = anchor.get("designation", "Anchor-Unit 72")
        anchor_role = anchor.get("role", "news anchor for the Qyr Interstellar Network")

        broadcast_name = (
            self.lore.get("broadcast_format", {}).get("name", "The Entropy Stream")
        )

        # Format all scenes for the prompt
        scene_blocks = []
        for scene in script.scenes:
            scene_blocks.append(
                f"SCENE: {scene.scene_id}\n"
                f"TITLE: {scene.scene_title}\n"
                f"DIALOGUE:\n{scene.anchor_dialogue}\n---"
            )
        all_scenes_text = "\n\n".join(scene_blocks)

        system = (
            f"You are a script editor for '{broadcast_name}', "
            f"an alien news broadcast. "
            f"The sole anchor is {anchor_name} ({anchor_role}). "
            "Fix ONLY these specific issues — do NOT rewrite or expand content:\n\n"
            "1. SINGLE VOICE: One anchor voice only. Remove any speaker labels, "
            "character switches, or lines attributed to characters other than the anchor.\n"
            "2. NO STAGE DIRECTIONS: Remove any remaining [brackets], *asterisk actions*, "
            "or (parenthetical directions) in the dialogue.\n"
            "3. NO REPETITION: If the same specific news story or fact appears in "
            "more than one scene, trim it from the secondary occurrence. "
            "Each story belongs in exactly one scene.\n"
            "4. TERMINOLOGY: Apply Qyr terminology consistently. "
            "Do not use real-world terms when a Qyr equivalent exists below.\n\n"
            f"QYR TERMINOLOGY REFERENCE (sample):\n{term_ref}\n\n"
            "Return ALL 9 scenes in order, even if unchanged.\n"
            "Format each scene EXACTLY as:\n"
            "SCENE: <SCENE_ID>\n"
            "<corrected dialogue only — no TITLE:, no labels>\n"
            "---"
        )

        user = (
            "Review and correct this broadcast script. "
            "Return all 9 scenes with any necessary corrections:\n\n"
            f"{all_scenes_text}"
        )

        raw = self._call_ollama(
            system, user, temperature=0.2, num_predict=12000, num_ctx=32768
        )

        revised = self._parse_editor_response(raw)

        changes = 0
        for scene in script.scenes:
            if scene.scene_id in revised:
                new_dialogue = revised[scene.scene_id].strip()
                if new_dialogue and new_dialogue != scene.anchor_dialogue.strip():
                    scene.anchor_dialogue = new_dialogue
                    changes += 1
                    logger.debug("LLM revised scene %s", scene.scene_id)

        return script, changes

    def _parse_editor_response(self, raw: str) -> Dict[str, str]:
        """Parse LLM editor response into {scene_id: corrected_dialogue} dict."""
        result: Dict[str, str] = {}

        # Split on SCENE: markers
        blocks = re.split(r"\nSCENE:\s*", "\n" + raw, flags=re.IGNORECASE)
        for block in blocks:
            block = block.strip()
            if not block:
                continue

            lines = block.split("\n", 1)
            scene_id = lines[0].strip().upper()
            if scene_id not in _CANONICAL_IDS:
                continue

            body = lines[1] if len(lines) > 1 else ""

            # Remove trailing scene separator
            body = re.sub(r"\n?---\s*$", "", body).strip()

            # Strip any TITLE: lines that leaked into the body
            body = re.sub(
                r"^TITLE:[^\n]*\n?", "", body,
                flags=re.MULTILINE | re.IGNORECASE,
            ).strip()

            if body:
                result[scene_id] = body

        return result

    # ------------------------------------------------------------------
    # HTTP helper
    # ------------------------------------------------------------------

    def _call_ollama(
        self,
        system: str,
        user: str,
        temperature: float = 0.2,
        num_predict: int = 12000,
        num_ctx: int = 32768,
    ) -> str:
        """POST a chat completion request to the local Ollama server."""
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
        logger.info(
            "Editor LLM call → %s  model=%s  num_ctx=%d",
            url, self.model, num_ctx,
        )
        resp = requests.post(url, json=payload, timeout=600)
        resp.raise_for_status()
        return resp.json()["message"]["content"]
