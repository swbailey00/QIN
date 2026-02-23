"""
News Ingestion Module for The Qyr Interstellar Network.

Fetches trending headlines from categorized RSS feeds,
returning structured NewsItem objects for downstream translation.

V2 Enhancement:
- Category-based feed organization for 7-scene structure
- GLOBAL, US_NEWS, US_POLITICS, WAR_SPORTS, FLUFF categories
- Article URL extraction for deep scraping
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

import feedparser

logger = logging.getLogger(__name__)

# Reddit feeds require a non-default User-Agent or they return 429.
REQUEST_HEADERS = {
    "User-Agent": "QIN-Pipeline/2.0 (Entropy Stream Research)"
}

# ---------------------------------------------------------------
# RSS Feed Endpoints — Categorized for 7-Scene Structure
# ---------------------------------------------------------------

# All available feeds
FEEDS = {
    # Global/International News — real article URLs, good scraping
    "bbc_world": "http://feeds.bbci.co.uk/news/world/rss.xml",
    "bbc_europe": "https://feeds.bbci.co.uk/news/world/europe/rss.xml",
    "bbc_asia": "https://feeds.bbci.co.uk/news/world/asia/rss.xml",
    "aljazeera_world": "https://www.aljazeera.com/xml/rss/all.xml",
    "reddit_worldnews": "https://www.reddit.com/r/worldnews/.rss",
    "google_world": "https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx1YlY4U0FtVnVHZ0pWVXlnQVAB?hl=en-US&gl=US&ceid=US:en",

    # US News (domestic, non-political) — NPR/BBC first (scrapeable)
    "npr_news": "https://feeds.npr.org/1001/rss.xml",
    "bbc_us": "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml",
    "reddit_news": "https://www.reddit.com/r/news/.rss",
    "google_us": "https://news.google.com/rss/topics/CAAqIggKIhxDQkFTRHdvSkwyMHZNRGxqTjNjd0VnSmxiaWdBUAE?hl=en-US&gl=US&ceid=US:en",

    # US Politics (Recursive Stupidity) — ideologically diverse: left + right + reddit
    "reddit_politics": "https://www.reddit.com/r/politics/.rss",
    "jacobin":         "https://jacobin.com/feed/",
    "commondreams":    "https://www.commondreams.org/rss.xml",
    "breitbart":       "https://feeds.feedburner.com/breitbart",
    "google_politics": "https://news.google.com/rss/topics/CAAqIggKIhxDQkFTRHdvSkwyMHZNRGx1YlY4U0FtVnVHQUFQAQ?hl=en-US&gl=US&ceid=US:en",

    # War/Conflict (Kinetic Sport) — Al Jazeera + BBC conflict feeds
    "aljazeera_conflict": "https://www.aljazeera.com/xml/rss/all.xml",
    "bbc_middle_east": "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml",
    "reddit_ukraine": "https://www.reddit.com/r/UkrainianConflict/.rss",
    "reddit_geopolitics": "https://www.reddit.com/r/geopolitics/.rss",

    # Entertainment/Fluff — Mental Floss + BBC science + ZeroHedge (financial doom comedy)
    "mentalfloss":          "https://www.mentalfloss.com/articles.rss",
    "bbc_science":          "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    "zerohedge":            "http://feeds.feedburner.com/zerohedge/feed",
    "reddit_upliftingnews": "https://www.reddit.com/r/UpliftingNews/.rss",
    "reddit_entertainment": "https://www.reddit.com/r/entertainment/.rss",
    "google_entertainment": "https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNREpxYW5RU0FtVnVHZ0pWVXlnQVAB?hl=en-US&gl=US&ceid=US:en",

    # Local Ozarks News — Springfield MO / Ozark Mountain range micro-sector
    # Note: verify these feed URLs before running; swap any dead feed for the Google fallback below
    "ozarksfirst":          "https://www.ozarksfirst.com/feed/",
    "ky3_news":             "https://www.ky3.com/rss.xml",
    "news_leader":          "https://www.news-leader.com/arcio/rss/",
    "joplin_globe":         "https://www.joplinglobe.com/search/?f=rss&t=article&l=25&s=start_time&sd=desc",
    # Google News fallback for Ozarks/Springfield MO region
    "google_ozarks":        "https://news.google.com/rss/search?q=ozarks+springfield+missouri&hl=en-US&gl=US&ceid=US:en",

    # Science/Tech (supplement)
    "reddit_science": "https://www.reddit.com/r/science/.rss",
    "reddit_technology": "https://www.reddit.com/r/technology/.rss",

    # General Google News (fallback)
    "google_news": "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en",
}

# Category to feed mapping — ordered by scrape quality:
# BBC/NPR/AJ first (real article URLs, fully scrapeable), Reddit/Google last (login walls, redirect blobs)
# US_POLITICS draws from left (jacobin, commondreams), right (breitbart), and reddit —
# the Qyr cannot distinguish ideological factions; all are "Recursive Stupidity operators."
# FLUFF includes ZeroHedge for financial doom spiral comedy — treated like a cat video.
FEED_CATEGORIES = {
    "GLOBAL":       ["bbc_europe", "bbc_asia", "bbc_world", "aljazeera_world", "reddit_worldnews", "google_world"],
    "US_NEWS":      ["npr_news", "bbc_us", "reddit_news", "google_us"],
    "LOCAL_OZARKS": ["ozarksfirst", "ky3_news", "news_leader", "joplin_globe", "google_ozarks"],
    "US_POLITICS":  ["breitbart", "google_politics", "reddit_politics", "commondreams", "jacobin"],
    "WAR_SPORTS":   ["aljazeera_conflict", "bbc_middle_east", "reddit_ukraine", "reddit_geopolitics"],
    "FLUFF":        ["mentalfloss", "bbc_science", "zerohedge", "reddit_upliftingnews", "reddit_entertainment"],
    # SPONSOR has no feed — content is synthetically generated by the LLM each cycle
}

# Title patterns that indicate a story is US-domestic — used to deprioritize them
# from the GLOBAL feed so the model gets genuinely international stories first.
_US_DOMESTIC_PATTERNS = [
    r'\btrump\b', r'\bbiden\b', r'\bcongress\b', r'\bsenate\b', r'\bhouse\b',
    r'\brepublican\b', r'\bdemocrat\b', r'\bsupreme court\b', r'\bwhite house\b',
    r'\bgop\b', r'\bdoj\b', r'\bfbi\b', r'\bcia\b', r'\bfda\b',
    r'\bamerica[n]?\b', r'\bu\.s\.\b', r'\bwashington\b',
]
_US_DOMESTIC_RE = re.compile(
    '|'.join(_US_DOMESTIC_PATTERNS), re.IGNORECASE
)

# Patterns that indicate an article is an opinion/essay/interview rather than hard news.
# Used to deprioritize these from US_POLITICS so the model gets actual political events.
_OPINION_PATTERNS = [
    r'\binterview\b', r'\bq\s*&\s*a\b', r'\bopinion\b', r'\bessay\b',
    r'\breview\b', r'\bwhy we\b', r'\bhow to\b', r'\banalysis\b',
    r'\bexplainer\b', r'\bcommentary\b', r'\bpodcast\b', r'\bread this\b',
    r'\bthe case for\b', r'\bthe case against\b',
]
_OPINION_RE = re.compile('|'.join(_OPINION_PATTERNS), re.IGNORECASE)

# Keywords for fallback categorization
CATEGORY_KEYWORDS = {
    "WAR_SPORTS": [
        "war", "conflict", "military", "attack", "troops", "battle", "invasion",
        "missile", "strike", "combat", "defense", "army", "navy", "weapon",
        "casualties", "offensive", "territory", "ceasefire"
    ],
    "US_POLITICS": [
        "congress", "senate", "house", "president", "election", "vote", "bill",
        "trump", "biden", "republican", "democrat", "legislation", "supreme court",
        "governor", "campaign", "poll", "gop", "dnc", "rnc"
    ],
    "GLOBAL": [
        "international", "europe", "asia", "africa", "china", "russia", "india",
        "uk", "france", "germany", "japan", "brazil", "australia", "united nations",
        "foreign", "ambassador", "treaty", "summit"
    ],
    "US_NEWS": [
        "us", "america", "american", "california", "texas", "florida", "new york",
        "state", "federal", "fda", "fbi", "cia", "homeland"
    ],
    "FLUFF": [
        "celebrity", "entertainment", "movie", "music", "sport", "game", "funny",
        "heartwarming", "viral", "cute", "animal", "pet", "festival", "award"
    ],
}


@dataclass
class NewsItem:
    """A single news headline with metadata."""

    title: str
    summary: str
    source: str
    url: Optional[str] = None  # Link to full article for deep scraping
    category: Optional[str] = None  # Assigned category

    def to_dict(self) -> dict:
        return asdict(self)


class NewsFetcher:
    """Fetches and categorizes top headlines from multiple RSS feeds."""

    def __init__(self, max_items_per_category: int = 3, max_items: int = 5):
        """
        Initialize the news fetcher.

        Args:
            max_items_per_category: Max items to fetch per category.
            max_items: Max items for legacy fetch_all() method.
        """
        self.max_items_per_category = max_items_per_category
        self.max_items = max_items

    def _extract_url(self, entry: dict, feed_name: str) -> Optional[str]:
        """
        Extract the actual article URL from an RSS entry.

        Google News RSS wraps the real URL, so we need to extract it.
        Reddit entries link to the Reddit post, but often contain the
        actual article URL in the content.
        """
        link = entry.get("link", "")

        if feed_name.startswith("google_"):
            # Google News links are direct to articles
            return link

        elif feed_name.startswith("reddit_"):
            # Reddit: try to find external article link in the RSS content HTML.
            # Link posts have: <a href="EXTERNAL_URL">[link]</a>
            # The href comes BEFORE the [link] text in the anchor tag.
            content = entry.get("content", [{}])
            if content and isinstance(content, list):
                html = content[0].get("value", "")
                # Correct pattern: href="URL">[link]
                match = re.search(r'href="([^"]+)"[^>]*>\[link\]', html)
                if match:
                    url = match.group(1)
                    # Skip if it's just a reddit link (self-post)
                    if "reddit.com" not in url:
                        return url
            # Fallback to the Reddit post itself
            return link

        return link

    def _categorize_by_keywords(self, title: str, summary: str) -> Optional[str]:
        """
        Attempt to categorize an item by keyword matching.

        Returns category name or None if no match.
        """
        text = f"{title} {summary}".lower()

        for category, keywords in CATEGORY_KEYWORDS.items():
            for keyword in keywords:
                if keyword in text:
                    return category

        return None

    def _fetch_feed(self, name: str, url: str) -> List[NewsItem]:
        """Parse a single RSS feed and return NewsItem list."""
        logger.info("Fetching feed: %s", name)
        feed = feedparser.parse(url, request_headers=REQUEST_HEADERS)

        if feed.bozo and not feed.entries:
            logger.warning("Feed '%s' returned an error: %s", name, feed.bozo_exception)
            return []

        items: List[NewsItem] = []
        for entry in feed.entries:
            title = entry.get("title", "").strip()
            # RSS summaries can contain HTML; grab plain-ish text.
            summary = entry.get("summary", entry.get("description", "")).strip()
            # Truncate very long summaries coming from Reddit self-posts.
            if len(summary) > 500:
                summary = summary[:497] + "..."

            # Extract article URL
            article_url = self._extract_url(entry, name)

            if title:
                items.append(NewsItem(
                    title=title,
                    summary=summary,
                    source=name,
                    url=article_url,
                ))
        return items

    def fetch_by_category(self, category: str) -> List[NewsItem]:
        """
        Fetch news items for a specific category.

        Args:
            category: One of GLOBAL, US_NEWS, US_POLITICS, WAR_SPORTS, FLUFF

        Returns:
            List of NewsItem objects with category assigned.
        """
        feeds = FEED_CATEGORIES.get(category, [])
        items: List[NewsItem] = []

        for feed_name in feeds:
            feed_url = FEEDS.get(feed_name)
            if feed_url:
                try:
                    fetched = self._fetch_feed(feed_name, feed_url)
                    for item in fetched:
                        item.category = category
                    items.extend(fetched)
                except Exception:
                    logger.exception("Failed to fetch feed '%s'", feed_name)

        # Deduplicate by title
        seen = set()
        unique = []
        for item in items:
            normalized = item.title.lower()
            if normalized not in seen:
                seen.add(normalized)
                unique.append(item)

        # For GLOBAL: sort so genuinely international stories come first.
        # US-domestic headlines (Trump, Congress, Supreme Court, etc.) are deprioritized
        # to the back of the list — they belong in US_NEWS or US_POLITICS.
        if category == "GLOBAL":
            international = [i for i in unique
                             if not _US_DOMESTIC_RE.search(i.title + " " + i.summary[:200])]
            us_centric = [i for i in unique
                          if _US_DOMESTIC_RE.search(i.title + " " + i.summary[:200])]
            unique = international + us_centric
            if us_centric:
                logger.info(
                    "GLOBAL feed: %d international, %d US-centric (deprioritized): %s",
                    len(international), len(us_centric),
                    [i.title[:50] for i in us_centric]
                )

        # For US_POLITICS: deprioritize opinion pieces, essays, interviews, and reviews.
        # Hard news events (votes, bills, scandals, policy) should appear before commentary.
        if category == "US_POLITICS":
            hard_news = [i for i in unique
                         if not _OPINION_RE.search(i.title + " " + i.summary[:200])]
            opinion = [i for i in unique
                       if _OPINION_RE.search(i.title + " " + i.summary[:200])]
            unique = hard_news + opinion
            if opinion:
                logger.info(
                    "US_POLITICS feed: %d hard news, %d opinion/essay (deprioritized): %s",
                    len(hard_news), len(opinion),
                    [i.title[:50] for i in opinion]
                )

        result = unique[:self.max_items_per_category]
        logger.info("Fetched %d items for category %s", len(result), category)
        return result

    def fetch_all_categorized(self) -> Dict[str, List[NewsItem]]:
        """
        Fetch news for all categories.

        Returns:
            Dict mapping category name to list of NewsItem objects.
        """
        result = {}
        for category in FEED_CATEGORIES.keys():
            result[category] = self.fetch_by_category(category)

        total = sum(len(items) for items in result.values())
        logger.info("Fetched %d total items across %d categories",
                   total, len(result))
        return result

    def fetch_all(self) -> List[NewsItem]:
        """
        Legacy method: Fetch headlines from every configured feed,
        deduplicate by title, and return the top results.

        Priority order: Google News first, then Reddit subs.
        """
        seen_titles: set[str] = set()
        collected: List[NewsItem] = []

        # Use a subset of feeds for legacy mode
        legacy_feeds = {
            "google_news": FEEDS["google_news"],
            "reddit_science": FEEDS["reddit_science"],
            "reddit_technology": FEEDS["reddit_technology"],
            "reddit_worldnews": FEEDS["reddit_worldnews"],
        }

        for feed_name, feed_url in legacy_feeds.items():
            try:
                items = self._fetch_feed(feed_name, feed_url)
                for item in items:
                    normalised = item.title.lower()
                    if normalised not in seen_titles:
                        seen_titles.add(normalised)
                        # Try to categorize
                        item.category = self._categorize_by_keywords(
                            item.title, item.summary
                        )
                        collected.append(item)
            except Exception:
                logger.exception("Failed to fetch feed '%s'", feed_name)

        result = collected[:self.max_items]
        logger.info("Collected %d headlines (requested %d)", len(result), self.max_items)
        return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    print("\n=== Testing Categorized Fetch ===\n")
    fetcher = NewsFetcher(max_items_per_category=2)
    categorized = fetcher.fetch_all_categorized()

    for category, items in categorized.items():
        print(f"\n--- {category} ({len(items)} items) ---")
        for item in items:
            print(f"  Title: {item.title[:60]}...")
            print(f"  Source: {item.source}")
            print()
