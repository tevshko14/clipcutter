"""Single-source-of-truth Motion Graphic Template Registry for ClipCutter.

Drives:
- Motion Studio visual gallery (categories, descriptions, trigger rules, caps, offline sample props)
- AI Motion Graphics Director prompt (`build_director_prompt`) — automatically omits disabled templates
  and reflects user-configured per-video frequency caps
- Post-generation cue normalization & cap enforcement (`normalize_and_enrich_cues`)
"""

from __future__ import annotations

import copy
from typing import Optional

# Offline crisp Fiscal.ai-style exhibit SVG data URI so `media_showcase` previews beautifully without disk files
_SAMPLE_EXHIBIT_SVG = (
    "data:image/svg+xml;utf8,"
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1200 620'>"
    "<defs><linearGradient id='g' x1='0' y1='0' x2='0' y2='1'>"
    "<stop offset='0%25' stop-color='%232DD4A8' stop-opacity='0.35'/>"
    "<stop offset='100%25' stop-color='%232DD4A8' stop-opacity='0.02'/>"
    "</linearGradient></defs>"
    "<rect width='1200' height='620' fill='%230B1026'/>"
    "<text x='48' y='62' fill='%239AA8C7' font-family='sans-serif' font-size='22' font-weight='700'>FISCAL.AI · QUARTERLY DATA CENTER REVENUE ($B)</text>"
    "<text x='48' y='108' fill='%23F8FAFC' font-family='sans-serif' font-size='44' font-weight='800'>$35.1B  +94%25 YoY</text>"
    "<g stroke='%231E294E' stroke-width='1.5'>"
    "<line x1='48' y1='180' x2='1152' y2='180'/><line x1='48' y1='290' x2='1152' y2='290'/>"
    "<line x1='48' y1='400' x2='1152' y2='400'/><line x1='48' y1='510' x2='1152' y2='510'/>"
    "</g>"
    "<path d='M 80 480 L 240 445 L 400 398 L 560 336 L 720 280 L 880 226 L 1080 165 L 1080 510 L 80 510 Z' fill='url(%23g)'/>"
    "<path d='M 80 480 L 240 445 L 400 398 L 560 336 L 720 280 L 880 226 L 1080 165' fill='none' stroke='%232DD4A8' stroke-width='6' stroke-linecap='round' stroke-linejoin='round'/>"
    "<circle cx='1080' cy='165' r='11' fill='%23F3CC7E' stroke='%230B1026' stroke-width='4'/>"
    "<g fill='%239AA8C7' font-family='monospace' font-size='18'>"
    "<text x='70' y='555'>Q1 24</text><text x='230' y='555'>Q2 24</text><text x='390' y='555'>Q3 24</text>"
    "<text x='550' y='555'>Q4 24</text><text x='710' y='555'>Q1 25</text><text x='870' y='555'>Q2 25</text><text x='1040' y='555' fill='%23F3CC7E'>Q3 25</text>"
    "</g></svg>"
)

TEMPLATE_CATEGORIES = [
    {"id": "all", "label": "All Templates"},
    {"id": "core", "label": "Charts & Cards"},
    {"id": "pro", "label": "Institutional Pro"},
    {"id": "overlay", "label": "Overlays & PiP"},
    {"id": "editorial", "label": "Editorial & Maps"},
]

TEMPLATE_REGISTRY: list[dict] = [
    # ── Core Charts & Full-Screen Cards (14) ──────────────────────────────────
    {
        "id": "stock_price_trace",
        "label": "Live Stock Price Trace (Yahoo Finance)",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 96,
        "when_ai_uses": "Mandatory >=1x on every stock video when introducing the ticker or discussing 1M/3M/6M/YTD/1Y/5Y price performance.",
        "prompt_spec": (
            '"stock_price_trace" (MANDATORY >=1x on every stock video! Full-screen live Yahoo Finance animated price curve + company logo + rolling price & % performance counter — BEST when introducing the stock or discussing its 1M/3M/6M/YTD/1Y/5Y chart & performance):\n'
            '   props: {"ticker": "NVDA", "companyName": "NVIDIA Corporation", "timeframe": "1Y"}'
        ),
        "sample_props": {
            "ticker": "NBIS",
            "companyName": "Nebius Group N.V.",
            "exchange": "NASDAQ",
            "currency": "USD",
            "timeframe": "1Y",
            "pricePoints": [21.4, 24.8, 23.1, 29.5, 34.2, 31.0, 38.6, 44.5, 41.2, 48.9, 55.4, 52.1, 61.8, 68.4],
            "dateLabels": ["Q1 '25", "Mid '25", "Latest"],
        },
    },
    {
        "id": "stock_drawdown_chart",
        "label": "Live Stock Drawdown Chart (Yahoo Finance)",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 96,
        "when_ai_uses": "Whenever a stock is down off its highs, in a pullback, selloff, or drawdown — shows authentic 0% peak-to-trough underwater drawdown instead of a plain price line.",
        "prompt_spec": (
            '"stock_drawdown_chart" (Full-screen live Yahoo Finance UNDERWATER DRAWDOWN CHART — 0% gold peak waterline, crimson underwater fill, rolling % off high & max drawdown trough pin + company logo — USE INSTEAD OF or alongside stock_price_trace whenever discussing a stock that is down, off its highs, in a pullback, selloff, or drawdown!):\n'
            '   props: {"ticker": "HOOD", "companyName": "Robinhood Markets", "timeframe": "1Y"}'
        ),
        "sample_props": {
            "ticker": "HOOD",
            "companyName": "Robinhood Markets, Inc.",
            "exchange": "NASDAQ",
            "timeframe": "1Y",
            "pricePoints": [88.0, 96.5, 108.2, 124.0, 138.4, 146.2, 134.0, 118.5, 122.4, 104.2, 92.8, 81.0, 76.2, 86.4],
            "dateLabels": ["Q1 '26", "Mid '26", "Latest"],
        },
    },
    {
        "id": "revenue_bars",
        "label": "Animated Financial Bar Chart",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 6.5,
        "preview_frame": 75,
        "when_ai_uses": "Whenever Tevis cites multi-quarter or multi-year revenue, EPS, CapEx, margins, or growth progression.",
        "prompt_spec": (
            '"revenue_bars" (Full-screen animated 3-6 bar financial chart — BEST whenever Tevis cites multi-quarter or multi-year revenue, EPS, CapEx, margins, or growth progression. `title` is the takeaway as a short sentence, max 9 words, using only facts he said; `subtitle` names what is measured):\n'
            '   props: {"pill": "FINANCIAL GROWTH", "title": "Revenue has grown three quarters in a row", "subtitle": "Quarterly revenue", "badgeText": "+94% YoY", "positive": true, "bars": [{"label": "Q1 \'25", "value": 26.0, "display": "$26.0B"}, {"label": "Q2 \'25", "value": 30.0, "display": "$30.0B"}, {"label": "Q3 \'25", "value": 35.1, "display": "$35.1B", "highlight": true}]}'
        ),
        "sample_props": {
            "pill": "FINANCIAL GROWTH",
            "title": "Data Center Quarterly Revenue",
            "subtitle": "5 consecutive quarters of accelerating AI demand",
            "badgeText": "+94% YoY",
            "positive": True,
            "bars": [
                {"label": "Q3 '24", "value": 18.1, "display": "$18.1B"},
                {"label": "Q4 '24", "value": 22.1, "display": "$22.1B"},
                {"label": "Q1 '25", "value": 26.0, "display": "$26.0B"},
                {"label": "Q2 '25", "value": 30.0, "display": "$30.0B"},
                {"label": "Q3 '25", "value": 35.1, "display": "$35.1B", "highlight": True},
            ],
        },
    },
    {
        "id": "timeline_milestones",
        "label": "Catalyst & Event Timeline",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 88,
        "when_ai_uses": "Chronological events, earnings/audit sequences, product roadmaps, or regulatory dates.",
        "prompt_spec": (
            '"timeline_milestones" (Full-screen 3-4 node glowing horizontal catalyst timeline — BEST when explaining chronological events, earnings/audit sequences, product roadmaps, or regulatory dates):\n'
            '   props: {"pill": "CATALYST TIMELINE", "title": "Key Milestones Sequence", "events": [{"date": "Q3 2026", "title": "Short event title", "subtitle": "Brief 4-6 word context", "sentiment": "bearish|gold|bullish"}]}'
        ),
        "sample_props": {
            "pill": "CATALYST TIMELINE",
            "title": "Blackwell & Rubin Deployment Roadmap",
            "events": [
                {"date": "Q1 2026", "title": "GB200 Volume Ramp", "subtitle": "Hyperscaler racks ship at scale", "sentiment": "gold"},
                {"date": "Q3 2026", "title": "GB300 Ultra Launch", "subtitle": "Higher HBM4 memory density", "sentiment": "bullish"},
                {"date": "H1 2027", "title": "Rubin Architecture", "subtitle": "Next-gen 3nm AI superchip", "sentiment": "bullish"},
            ],
        },
    },
    {
        "id": "verdict_gauge",
        "label": "Conviction / Risk-Reward Gauge",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 1,
        "default_duration_sec": 7.0,
        "preview_frame": 84,
        "when_ai_uses": "Tevis's final verdict, valuation judgment, or risk/reward takeaway (default cap: 1 per video).",
        "prompt_spec": (
            '"verdict_gauge" (Full-screen animated 180-degree semicircle conviction/risk-reward needle meter — BEST for Tevis\'s final verdict, valuation judgment, or risk/reward takeaway):\n'
            '   props: {"pill": "CONVICTION CHECK", "ticker": "NVDA", "title": "Risk / Reward Assessment", "score": 78, "verdict": "HIGH CONVICTION", "leftLabel": "BEARISH", "midLabel": "NEUTRAL", "rightLabel": "BULLISH", "reasons": ["Reason 1", "Reason 2", "Reason 3"]}'
        ),
        "sample_props": {
            "pill": "CONVICTION CHECK",
            "ticker": "NBIS",
            "title": "Asymmetric Risk / Reward Verdict",
            "score": 82,
            "verdict": "HIGH CONVICTION",
            "leftLabel": "BEARISH",
            "midLabel": "NEUTRAL",
            "rightLabel": "BULLISH",
            "reasons": [
                "Contracted hyperscaler backlog covers 2026–2028 ramp",
                "Net cash balance sheet cushions CapEx cycle",
                "Trading at 35% discount to private neo-cloud peers",
            ],
        },
    },
    {
        "id": "catalyst_chart",
        "label": "Real Stock Chart + Catalysts",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.5,
        "preview_frame": 95,
        "when_ai_uses": "Discussing a stock's price action paired with 2–4 specific catalysts or commercial deals.",
        "prompt_spec": (
            '"catalyst_chart" (Full-screen real Yahoo Finance stock chart + 2-4 stacked catalyst cards — BEST whenever discussing a stock\'s price + multiple catalysts/deals):\n'
            '   props: {"ticker": "NBIS", "companyName": "Nebius Group", "headline": "Short 5-7 word headline", "priceBadge": "$80 / sh", "pinLabel": "Prior Level", "rightKicker": "KEY CATALYSTS", "rightTitle": "Same Price. Bigger Business.", "catalysts": [{"title": "Meta Agreement", "subtitle": "Hyperscaler cloud deal", "tag": "NEW DEAL", "delaySec": 0.9}]}'
        ),
        "sample_props": {
            "ticker": "NBIS",
            "companyName": "Nebius Group",
            "currency": "USD",
            "headline": "Same Price, Vastly Larger Backlog",
            "priceBadge": "$68 / sh",
            "pinLabel": "Breakout Zone",
            "rightKicker": "KEY CATALYSTS",
            "rightTitle": "What Changed Underneath",
            "pricePoints": [32, 36, 34, 41, 46, 44, 52, 59, 55, 63, 68, 65, 71, 68],
            "catalysts": [
                {"title": "Hyperscaler Cluster Deal", "subtitle": "Multi-year GPU capacity commitment", "tag": "CONTRACT", "delaySec": 0.5},
                {"title": "Finland 75MW Expansion", "subtitle": "Low-cost hydro power advantage", "tag": "CAPACITY", "delaySec": 1.1},
                {"title": "Avride Autonomy Spinout", "subtitle": "Hidden sum-of-the-parts optionality", "tag": "UPSIDE", "delaySec": 1.7},
            ],
        },
    },
    {
        "id": "time_rewind",
        "label": "Time Rewind + Entry Price",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 5.5,
        "preview_frame": 78,
        "when_ai_uses": "Whenever Tevis says 'go back in time' or recalls an earlier entry price / valuation date.",
        "prompt_spec": (
            '"time_rewind" (Full-screen animated calendar rewind + stock entry ticket — BEST for "go back in time / remember when X traded at $Y"):\n'
            '   props: {"pill": "Rewind · Mar 2026", "targetDate": "MAR 2026", "ticker": "NBIS", "companyName": "Nebius Group", "priceText": "$80", "subLabel": "per share"}'
        ),
        "sample_props": {
            "pill": "Rewind · Mar 2026",
            "targetDate": "MAR 2026",
            "ticker": "SOFI",
            "companyName": "SoFi Technologies",
            "priceText": "$7.80",
            "subLabel": "per share entry",
        },
    },
    {
        "id": "stat_hero",
        "label": "Big Stat & Report Stack",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 6.0,
        "preview_frame": 72,
        "when_ai_uses": "Dramatic headline figure — billions in CapEx, filing page counts, percentage jumps, or user milestones.",
        "prompt_spec": (
            '"stat_hero" (One big number beside Tevis, who stays on camera — BEST for a dramatic headline number: pages, $ millions/billions, %, years. `statUnit` finishes the sentence the number starts, in plain words, e.g. 5% + "of all Ethereum is now owned by BitMine"):\n'
            '   props: {"pill": "Short top pill", "docHeader": "Report / Company", "docTitle": "SHORT TITLE", "docSub": "Date / Context", "prefix": "$", "statNumber": 550, "suffix": "M", "statUnit": "of stock could be sold", "sentiment": "gold|bullish|bearish"}'
        ),
        "sample_props": {
            "pill": "SEC 10-K DEEP DIVE",
            "docHeader": "Fundamentals of Investing",
            "docTitle": "ANNUAL FILING",
            "docSub": "FY 2026 Capital Plan",
            "prefix": "$",
            "statNumber": 45,
            "suffix": "B",
            "statUnit": "AI Infrastructure Backlog",
            "sentiment": "gold",
        },
    },
    {
        "id": "news_callout",
        "label": "News Headline Pop-Out",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 6.0,
        "preview_frame": 68,
        "when_ai_uses": "Citing a breaking market headline, analyst report, or specific percentage move.",
        "prompt_spec": (
            '"news_callout" (Full-screen news/research headline with magnified glowing highlight strip — BEST when citing a specific news event, headline, or percentage move):\n'
            '   props: {"sourcePill": "Market News · Date", "sectionLabel": "MARKETS", "headline": "Full punchy headline", "highlight": "exact 3-5 word phrase to magnify", "snippet": "1-sentence context", "sentiment": "gold|bullish|bearish"}'
        ),
        "sample_props": {
            "sourcePill": "Market Desk · Today",
            "sectionLabel": "SEMICONDUCTORS",
            "headline": "Micron Sells Out Entire 2026 HBM4 Memory Supply Ahead of Schedule",
            "highlight": "Entire 2026 HBM4 Memory Supply",
            "snippet": "Gross margins projected to expand by 620 bps as AI server demand absorbs wafer capacity.",
            "sentiment": "bullish",
        },
    },
    {
        "id": "quote_highlight",
        "label": "Document Quote Highlighter",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 6.5,
        "preview_frame": 76,
        "when_ai_uses": "Notable thesis sentence, shareholder letter excerpt, or filing passage worth highlighting.",
        "prompt_spec": (
            '"quote_highlight" (Full-screen crisp white document card with animated gold highlighter sweep — BEST for a notable thesis statement, letter excerpt, or CEO quote):\n'
            '   props: {"pill": "KEY INSIGHT", "source": "Source / Context", "beforeText": "Short lead-in context", "highlightText": "Exact punchy sentence to highlight", "afterText": ""}'
        ),
        "sample_props": {
            "pill": "SHAREHOLDER LETTER",
            "source": "Q3 FY26 Earnings Transcript",
            "beforeText": "Management emphasized that demand continues to outstrip power-ready capacity: ",
            "highlightText": "every megawatt coming online through 2027 is already contracted at superior unit economics.",
            "afterText": " Capital payback remains under 20 months.",
        },
    },
    {
        "id": "price_vs_fundamentals",
        "label": "Price vs. Fundamentals Gap",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 96,
        "when_ai_uses": "Contrasting flat/falling stock price against rising earnings/revenue to illustrate a valuation discount.",
        "prompt_spec": (
            '"price_vs_fundamentals" (Full-screen: how a share price moved against the revenue or profit of that company. ONLY when Tevis compares a share price with the business behind it. For any other contrast use `metric_compare` or `thesis_split`. ClipCutter draws both lines from company filings and real prices, so never put figures in it. `ticker`: the stock. `metric`: "revenue" or "profit", whichever he means ("revenue" for "the business" or "fundamentals"). `since`: "YYYY-MM" if he names the moment he compares with, else "". `ahead`: "business" when the business grew more than the price, "price" when the price ran ahead):\n'
            '   props: {"ticker": "SOFI", "metric": "revenue", "since": "2025-11", "ahead": "business", "pill": "Conviction Check", "title": "Why Drawdowns Create Mispricing", "subtitle": "Business growth vs. stock price", "topSeries": "Business Fundamentals", "bottomSeries": "Stock Price", "gapTitle": "THE DISCOUNT GAP", "gapSub": "Bigger business, same price"}'
        ),
        "sample_props": {
            "pill": "VALUATION DISCONNECT",
            "title": "Why Pullbacks Create Asymmetric Entry Points",
            "subtitle": "Contracted ARR growth vs. compressed multiple",
            "topSeries": "Business Fundamentals",
            "bottomSeries": "Stock Price",
            "gapTitle": "THE DISCOUNT GAP",
            "gapSub": "3x larger backlog, same multiple",
        },
    },
    {
        "id": "agenda_roadmap",
        "label": "3-Part Video Roadmap",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 1,
        "default_duration_sec": 6.5,
        "preview_frame": 88,
        "when_ai_uses": "Once in the intro hook when Tevis previews the 3 key parts of the video (never in body segments).",
        "prompt_spec": (
            '"agenda_roadmap" (Full-screen 3-part "In this video" roadmap — BEST once in the intro hook when Tevis previews 3 things he\'ll cover):\n'
            '   props: {"heading": "In this video", "items": [{"title": "Point 1", "subtitle": "Short sub", "delaySec": 0.2}, {"title": "Point 2", "subtitle": "Short sub", "delaySec": 1.2}, {"title": "Point 3", "subtitle": "Short sub", "delaySec": 2.2}]}'
        ),
        "sample_props": {
            "heading": "In this video",
            "items": [
                {"title": "The $20B Backlog Catalyst", "subtitle": "Breaking down new hyperscaler demand", "delaySec": 0.2},
                {"title": "CapEx & Power Bottleneck", "subtitle": "Funding bridge and 2027 delivery risks", "delaySec": 0.9},
                {"title": "2028 Price Targets", "subtitle": "Bear, Base, and Bull valuation models", "delaySec": 1.6},
            ],
        },
    },
    {
        "id": "metric_compare",
        "label": "Side-by-Side Comparison",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 6.5,
        "preview_frame": 72,
        "when_ai_uses": "Two-column institutional comparison: Then vs. Now, Bull vs. Bear, or Company A vs. Company B.",
        "prompt_spec": (
            '"metric_compare" (Full-screen comparison — BEST for Then vs Now, Bull vs Bear, Company A vs Company B. `title` is the takeaway as a short sentence, max 9 words, using only facts he said. Give both values in the same unit, and name the period in both titles when it is before and after):\n'
            '   props: {"pill": "COMPARISON", "title": "Data center revenue jumped to $45B", "leftTitle": "Then", "leftValue": "$10B", "leftBullets": ["Point 1", "Point 2"], "rightTitle": "Today", "rightValue": "$45B", "rightBullets": ["Upgrade 1", "Upgrade 2"]}'
        ),
        "sample_props": {
            "pill": "THEN VS. TODAY",
            "leftTitle": "FY 2024",
            "leftValue": "$1.4B",
            "leftBullets": ["Single-region GPU cluster", "18% gross margin profile", "Unproven enterprise pipeline"],
            "rightTitle": "FY 2026E",
            "rightValue": "$6.8B",
            "rightBullets": ["7 global hyperscale campuses", "58% cloud gross margins", "Multi-year contracted backlog"],
        },
    },
    {
        "id": "media_showcase",
        "label": "Your slide in a gold frame",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": False,
        "director_selectable": False,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 60,
        "when_ai_uses": "Automatically wraps user-supplied Fiscal.ai charts, SEC filing screenshots, and Phase 3 exhibits.",
        "prompt_spec": "",
        "sample_props": {
            "sourcePill": "FISCAL.AI DATA",
            "ticker": "NVDA",
            "headline": "Data Center Quarterly Revenue Expansion",
            "subline": "Source: Fiscal.ai Institutional Terminal",
            "imageUrl": _SAMPLE_EXHIBIT_SVG,
        },
    },
    {
        "id": "chapter_bumper",
        "label": "Kinetic Chapter Divider",
        "category": "core",
        "category_label": "Charts & Cards",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 3,
        "default_duration_sec": 4.0,
        "preview_frame": 50,
        "when_ai_uses": "Major topic or chapter transitions in body segments (min 90s apart; default cap: 3 per video).",
        "prompt_spec": (
            '"chapter_bumper" (SPECIALTY — USE ONLY on major topic/chapter transitions in body segments, max 2-3 per video, ~3.5s duration):\n'
            '   props: {"partNumber": "PART 02", "title": "The $45B Funding Catch", "subtitle": "Breaking down debt, prepayments, and dilution risk", "ticker": "NBIS"}'
        ),
        "sample_props": {
            "partNumber": "PART 02",
            "title": "The $45B Funding Catch",
            "subtitle": "Breaking down debt, customer prepayments, and dilution math",
            "ticker": "NBIS",
        },
    },

    # ── Institutional Pro Full-Screen (8) ─────────────────────────────────────
    {
        "id": "bull_bear_matrix",
        "label": "Bull vs. Bear Split Scorecard",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 1,
        "default_duration_sec": 7.5,
        "preview_frame": 78,
        "when_ai_uses": "USE ONLY when Tevis explicitly weighs both upside Bull arguments and downside Bear risks (default cap: 1).",
        "prompt_spec": (
            '"bull_bear_matrix" (SPECIALTY — USE ONLY WHEN Tevis explicitly weighs both upside Bull arguments and downside Bear risks; max 1 per video! Full-screen 2-column Emerald Bull vs. Crimson Bear scorecard):\n'
            '   props: {"kicker": "THESIS TRADEOFF", "ticker": "NBIS", "title": "Bull Case vs. Bear Case", "bullPoints": ["Point 1", "Point 2", "Point 3"], "bearPoints": ["Risk 1", "Risk 2", "Risk 3"], "verdictNote": "Short 1-line bottom line"}'
        ),
        "sample_props": {
            "kicker": "THESIS TRADEOFF",
            "ticker": "NBIS",
            "title": "Bull Case vs. Bear Case",
            "bullPoints": [
                "Sold-out Blackwell GPU clusters with 19-month payback",
                "Zero legacy debt & $3.2B balance sheet cash",
                "European sovereign AI demand tailwind",
            ],
            "bearPoints": [
                "2027 power interconnect delays could push revenue",
                "Heavy upfront CapEx requires disciplined financing",
                "Hyperscaler in-house ASIC competition long-term",
            ],
            "verdictNote": "Execution on power delivery decides the 3x re-rating",
        },
    },
    {
        "id": "valuation_ladder",
        "label": "Peer Valuation Comps Table",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.5,
        "preview_frame": 76,
        "when_ai_uses": "USE ONLY when Tevis compares valuation multiples or margins across 3–5 peer companies.",
        "prompt_spec": (
            '"valuation_ladder" (SPECIALTY — USE ONLY WHEN Tevis compares valuation multiples or margins across 3-5 peer companies):\n'
            '   props: {"kicker": "PEER COMPS", "title": "AI Cloud Valuation Comparison", "columns": ["Fwd P/E", "EV/Sales", "Growth", "Margin"], "rows": [{"ticker": "NBIS", "name": "Nebius", "values": ["18x", "6.2x", "+140%", "58%"], "highlight": true}, {"ticker": "CRWV", "name": "CoreWeave", "values": ["24x", "8.9x", "+115%", "54%"], "highlight": false}], "footerNote": "Forward consensus estimates"}'
        ),
        "sample_props": {
            "kicker": "PEER COMPS",
            "title": "AI Cloud & Compute Valuation Ladder",
            "columns": ["Fwd P/E", "EV/Sales", "Rev Growth", "Gross Margin"],
            "rows": [
                {"ticker": "NBIS", "name": "Nebius Group", "values": ["18.4x", "6.2x", "+142%", "58%"], "highlight": True},
                {"ticker": "CRWV", "name": "CoreWeave", "values": ["24.1x", "8.9x", "+118%", "54%"], "highlight": False},
                {"ticker": "NVDA", "name": "NVIDIA Corp", "values": ["28.5x", "16.4x", "+68%", "75%"], "highlight": False},
                {"ticker": "ORCL", "name": "Oracle Cloud", "values": ["23.0x", "7.8x", "+24%", "71%"], "highlight": False},
            ],
            "footerNote": "Forward consensus institutional estimates",
        },
    },
    {
        "id": "waterfall_bridge",
        "label": "Cash / CapEx Waterfall Bridge",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.5,
        "preview_frame": 82,
        "when_ai_uses": "USE ONLY when breaking down how a large dollar figure splits into components (CapEx funding, FCF bridge).",
        "prompt_spec": (
            '"waterfall_bridge" (SPECIALTY — USE ONLY WHEN Tevis breaks down how a big dollar figure splits into components like CapEx funding, cash flow bridge, or revenue-to-FCF math):\n'
            '   props: {"kicker": "FUNDING BRIDGE", "ticker": "NBIS", "title": "How $45B CapEx Gets Funded", "unit": "$B", "steps": [{"label": "Total CapEx", "value": 45, "display": "$45B", "kind": "start"}, {"label": "Prepayments", "value": -14, "display": "-$14B", "kind": "sub"}, {"label": "Debt", "value": -18, "display": "-$18B", "kind": "sub"}, {"label": "Net Gap", "value": 13, "display": "$13B", "kind": "total"}], "summaryNote": "Only $13B requires new capital"}'
        ),
        "sample_props": {
            "kicker": "FUNDING BRIDGE",
            "ticker": "NBIS",
            "title": "How the $45B Data Center CapEx Gets Funded",
            "unit": "$B",
            "steps": [
                {"label": "Total CapEx", "value": 45, "display": "$45B", "kind": "start"},
                {"label": "Prepayments", "value": -14, "display": "-$14B", "kind": "sub"},
                {"label": "Asset Debt", "value": -18, "display": "-$18B", "kind": "sub"},
                {"label": "Cash On Hand", "value": -4, "display": "-$4B", "kind": "sub"},
                {"label": "Net Equity Gap", "value": 9, "display": "$9B", "kind": "total"},
            ],
            "summaryNote": "Customer prepayments & GPU-backed debt cover 71% of buildout",
        },
    },
    {
        "id": "scenario_projector",
        "label": "Bear / Base / Bull Scenario Cards",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 1,
        "default_duration_sec": 7.5,
        "preview_frame": 80,
        "when_ai_uses": "USE ONLY when Tevis lays out Bear / Base / Bull future price targets, market caps, or CAGR scenarios (cap: 1).",
        "prompt_spec": (
            '"scenario_projector" (SPECIALTY — USE ONLY WHEN Tevis lays out Bear / Base / Bull future price targets, market caps, or multi-year CAGR projections; max 1 per video):\n'
            '   props: {"kicker": "VALUATION SCENARIOS", "ticker": "NBIS", "title": "2028 Price & Return Scenarios", "horizon": "2028 TARGET", "currentPrice": "$38", "scenarios": [{"tier": "BEAR CASE", "target": "$32", "upside": "-16%", "assumption": "Slower buildout"}, {"tier": "BASE CASE", "target": "$74", "upside": "+95% (25% CAGR)", "assumption": "Contracted backlog ramps", "highlight": true}, {"tier": "BULL CASE", "target": "$118", "upside": "+210% (45% CAGR)", "assumption": "Full capacity + re-rating"}]}'
        ),
        "sample_props": {
            "kicker": "VALUATION SCENARIOS",
            "ticker": "NBIS",
            "title": "2028 Price & Return Scenarios",
            "horizon": "2028 TARGET",
            "currentPrice": "$38",
            "scenarios": [
                {"tier": "BEAR CASE", "target": "$32", "upside": "-16%", "assumption": "Power delays & 12x multiple"},
                {"tier": "BASE CASE", "target": "$74", "upside": "+95% (25% CAGR)", "assumption": "Contracted backlog ramps on plan", "highlight": True},
                {"tier": "BULL CASE", "target": "$118", "upside": "+210% (45% CAGR)", "assumption": "Full 1GW utilization + peer re-rate"},
            ],
        },
    },
    {
        "id": "money_flow",
        "label": "Follow The Money",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 1,
        "default_duration_sec": 14.0,
        "max_duration_sec": 45.0,
        "preview_frame": 330,
        "when_ai_uses": "USE ONLY when Tevis explains one company funding, lending to or paying two or three others (cap: 1).",
        "prompt_spec": (
            '"money_flow" (SPECIALTY — USE ONLY WHEN Tevis explains one company funding, lending to, investing in or paying 1-3 others, especially when that money comes back as sales; max 1 per video; start when he names the first company, end when he finishes the point, up to 45s):\n'
            '   props: {"title": "NVIDIA is helping its customers pay", "turn": "The money comes back as chip sales", "hub": "NVIDIA", "hubNote": "Sells the chips", "parties": [{"name": "Oracle", "sub": "Lender reported as NVIDIA", "gives": "$15.7B loan facility", "note": "Not drawn yet", "planned": true, "returns": true}]}\n'
            '   "gives" is what that company gets from the hub. "planned" is true for anything proposed, in talks or not paid yet. "returns" is true ONLY if he says that money comes back to the hub. "turn" is the closing line in his words; leave it out if he never makes that point.'
        ),
        "sample_props": {
            "title": "NVIDIA is helping its customers pay",
            "turn": "The money comes back as chip sales",
            "hub": "NVIDIA",
            "hubNote": "Sells the chips",
            "parties": [
                {"name": "Amazon", "sub": "", "gives": "Up to 364 days to pay", "note": "Reported", "planned": False, "returns": True},
                {"name": "Oracle", "sub": "Lender reported as NVIDIA", "gives": "$15.7B loan facility", "note": "Not drawn yet", "planned": True, "returns": True},
                {"name": "Anthropic", "sub": "From outside lenders", "gives": "Helping raise $17B", "note": "In talks", "planned": True, "returns": True},
            ],
        },
    },
    {
        "id": "price_math",
        "label": "Price Target Math",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 1,
        "default_duration_sec": 20.0,
        "max_duration_sec": 75.0,
        "preview_frame": 585,
        "when_ai_uses": "USE ONLY when Tevis works a price target out loud: revenue × margin × multiple, or earnings per share × multiple (cap: 1).",
        "prompt_spec": (
            '"price_math" (SPECIALTY — USE ONLY WHEN Tevis works a price target out loud, saying the revenue and profit margin (or earnings per share) AND the earnings multiple; if he only gives the finished targets use scenario_projector; max 1 per video; start at the first figure, end after the last price, up to 75s, with no other cue inside it):\n'
            '   props: {"title": "What Credo could be worth", "today": "$90", "shares": "", "cases": [{"name": "Bear", "revenue": "$3B", "margin": "20%", "eps": "$2.93", "multiple": "15x", "price": "$44"}]}\n'
            '   1-3 cases in the order he says them. Copy each figure exactly as he says it and leave out any he doesn\'t give. NEVER work one out: the app does the sum and rejects the graphic if his price doesn\'t match it. "price" is the target he says; "today" is the share price he says it trades at.'
        ),
        "sample_props": {
            "title": "What Credo could be worth",
            "today": "$90",
            "shares": "",
            "cases": [
                {"name": "Bear", "revenue": "$3B", "margin": "20%", "eps": "$2.93", "multiple": "15x", "price": "$44"},
                {"name": "Base", "revenue": "$4B", "margin": "30%", "eps": "", "multiple": "22x", "price": "$129"},
                {"name": "Bull", "revenue": "$4.8B", "margin": "35%", "eps": "", "multiple": "28x", "price": "$229"},
            ],
        },
    },
    {
        "id": "beat_bar",
        "label": "The bar to clear",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 2,
        "default_duration_sec": 8.0,
        "preview_frame": 200,
        "when_ai_uses": "USE ONLY when Tevis gives both what was expected and what was reported or guided, for the same measure (cap: 2).",
        "prompt_spec": (
            '"beat_bar" (SPECIALTY — USE ONLY WHEN Tevis says BOTH what was expected AND what came in, for the same measure, where higher is better; for several measures at once use earnings_scorecard; max 2 per video):\n'
            '   props: {"title": "Revenue came in ahead", "label": "NVIDIA Q3 revenue", "expected": "$33.2B", "actual": "$35.1B", "expectedLabel": "Wall Street expected", "actualLabel": "Reported"}\n'
            '   Copy both figures exactly as he says them, in the same kind of unit. expectedLabel says whose expectation it was; actualLabel is "Reported" or "Company guided". NEVER write the difference: the app works it out.'
        ),
        "sample_props": {
            "title": "Revenue came in ahead",
            "label": "NVIDIA Q3 revenue",
            "expected": "$33.2B",
            "actual": "$35.1B",
            "expectedLabel": "Wall Street expected",
            "actualLabel": "Reported",
        },
    },
    {
        "id": "company_slice",
        "label": "Your slice (dilution and buybacks)",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 1,
        "default_duration_sec": 8.0,
        "preview_frame": 200,
        "when_ai_uses": "USE ONLY when Tevis says how much the share count rose (dilution) or fell (buybacks) (cap: 1).",
        "prompt_spec": (
            '"company_slice" (SPECIALTY — USE ONLY WHEN Tevis explains dilution or a buyback AND says the share count before and after, or the percentage it changed by; max 1 per video):\n'
            '   props: {"title": "More shares, smaller piece", "sharesBefore": "205M", "sharesAfter": "250M", "beforeLabel": "a year ago", "afterLabel": "today", "change": "", "direction": "more"}\n'
            '   Give both counts, or leave them empty and put the percentage the SHARE COUNT changed by in "change". direction is "more" for new shares and "fewer" for a buyback. NEVER write how much smaller a holding gets: the app works it out.'
        ),
        "sample_props": {
            "title": "More shares, smaller piece",
            "sharesBefore": "205M",
            "sharesAfter": "250M",
            "beforeLabel": "a year ago",
            "afterLabel": "today",
            "change": "",
            "direction": "more",
        },
    },
    {
        "id": "call_receipt",
        "label": "The receipt (a call you made)",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": False,
        "default_cap": 1,
        "default_duration_sec": 10.0,
        "preview_frame": 240,
        "when_ai_uses": "Never on its own. You pick the moment from one of your past videos.",
        "prompt_spec": "",
        "sample_props": {
            "title": "",
            "quote": "I think the market is mispricing the backlog here, and I'm adding shares.",
            "saidOn": "2026-10-01",
            "ticker": "NBIS",
            "companyName": "Nebius",
            "pricePoints": [42, 41.2, 44.8, 46.5, 45.2, 51, 53, 57.5, 56, 61, 63, 62, 66, 69, 68.4],
            "priceDates": ["2026-10-01", "2026-10-06", "2026-10-12", "2026-10-16", "2026-10-22", "2026-10-28", "2026-11-03", "2026-11-09", "2026-11-13", "2026-11-19", "2026-11-25", "2026-12-01", "2026-12-07", "2026-12-14", "2026-12-18"],
        },
    },
    {
        "id": "ecosystem_flywheel",
        "label": "Supply Chain / Business Flywheel",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 82,
        "when_ai_uses": "USE ONLY when explaining a 3–4 step supply chain, value chain, or compounding business moat.",
        "prompt_spec": (
            '"ecosystem_flywheel" (SPECIALTY — USE ONLY WHEN Tevis explains a 3-4 step supply chain, value chain, or compounding business moat):\n'
            '   props: {"kicker": "BUSINESS MOAT", "title": "How The AI Stack Compounds", "nodes": [{"step": "01", "title": "GPU Clusters", "subtitle": "Next-gen Blackwell racks", "metric": "1GW+"}, {"step": "02", "title": "AI Cloud", "subtitle": "Managed inference stack", "metric": "Higher Margin"}, {"step": "03", "title": "Enterprise Lock-In", "subtitle": "Multi-year contracts", "metric": "$20B Backlog"}], "cycleNote": "Scale lowers unit cost and deepens retention"}'
        ),
        "sample_props": {
            "kicker": "BUSINESS MOAT",
            "title": "How SoFi's Financial Services Flywheel Compounds",
            "nodes": [
                {"step": "01", "title": "Low-Cost Deposits", "subtitle": "Direct-deposit member growth", "metric": "$26B+"},
                {"step": "02", "title": "Cross-Sell Engine", "subtitle": "Invest, Credit Card & Loans", "metric": "10.1M Members"},
                {"step": "03", "title": "Fee-Based Mix", "subtitle": "Galileo + Loan Platform fees", "metric": "Capital-Light"},
            ],
            "cycleNote": "Lower funding cost drives higher product margins and sticky multi-product retention",
        },
    },
    {
        "id": "earnings_scorecard",
        "label": "Beat / Miss Earnings Report Card",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 2,
        "default_duration_sec": 7.0,
        "preview_frame": 76,
        "when_ai_uses": "USE ONLY when Tevis reads actual quarterly Revenue/EPS/Guidance Beat or Miss figures (cap: 2).",
        "prompt_spec": (
            '"earnings_scorecard" (SPECIALTY — USE ONLY WHEN Tevis reads actual quarterly Revenue/EPS/Guidance Beat or Miss numbers):\n'
            '   props: {"kicker": "EARNINGS REPORT", "ticker": "NVDA", "quarter": "Q3 FY26", "metrics": [{"label": "Revenue", "actual": "$35.1B", "estimate": "$33.2B", "delta": "+5.7%", "status": "beat"}, {"label": "EPS", "actual": "$0.81", "estimate": "$0.75", "delta": "+8.0%", "status": "beat"}, {"label": "Guidance", "actual": "$37.5B", "estimate": "$37.0B", "delta": "RAISED", "status": "raised"}], "headlineNote": "Clean beat and raise across every segment"}'
        ),
        "sample_props": {
            "kicker": "EARNINGS REPORT",
            "ticker": "NVDA",
            "quarter": "Q3 FY26",
            "metrics": [
                {"label": "Revenue", "actual": "$35.1B", "estimate": "$33.2B", "delta": "+5.7%", "status": "beat"},
                {"label": "Adjusted EPS", "actual": "$0.81", "estimate": "$0.75", "delta": "+8.0%", "status": "beat"},
                {"label": "Next-Q Guidance", "actual": "$37.5B", "estimate": "$37.0B", "delta": "RAISED", "status": "raised"},
            ],
            "headlineNote": "Clean triple beat & raise led by Data Center acceleration",
        },
    },
    {
        "id": "portfolio_allocation",
        "label": "Portfolio Allocation Ring",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 2,
        "default_duration_sec": 7.0,
        "preview_frame": 82,
        "when_ai_uses": "USE ONLY when discussing personal portfolio weights, position sizing, or Buy/Sell/Trim actions (cap: 2).",
        "prompt_spec": (
            '"portfolio_allocation" (SPECIALTY — USE ONLY WHEN Tevis discusses his personal portfolio weights, position sizing, or Buy/Sell/Trim actions):\n'
            '   props: {"kicker": "MY PORTFOLIO", "title": "AI & Fintech Position Sizing", "actionBadge": "BOUGHT $25K", "actionTone": "bullish|bearish|gold", "centerLabel": "CORE BOOK", "centerValue": "4 Themes", "slices": [{"label": "AI Infra", "weight": 38, "note": "NVDA · NBIS"}, {"label": "Fintech", "weight": 26, "note": "SOFI"}, {"label": "Cash", "weight": 16, "note": "Dry powder"}]}'
        ),
        "sample_props": {
            "kicker": "MY PORTFOLIO",
            "title": "High-Conviction Core Allocation",
            "actionBadge": "ADDED TO NBIS",
            "actionTone": "bullish",
            "centerLabel": "CORE BOOK",
            "centerValue": "4 Themes",
            "slices": [
                {"label": "AI Infrastructure", "weight": 42, "note": "NBIS · NVDA · MU"},
                {"label": "Fintech & Digital", "weight": 26, "note": "SOFI"},
                {"label": "Space & Defense", "weight": 18, "note": "RKLB · ONDS"},
                {"label": "Cash / Dry Powder", "weight": 14, "note": "T-Bills"},
            ],
        },
    },
    {
        "id": "exec_quote_card",
        "label": "Executive / Analyst Soundbite",
        "category": "pro",
        "category_label": "Institutional Pro",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 72,
        "when_ai_uses": "USE ONLY when quoting a named CEO, CFO, or Wall Street analyst from an interview or earnings call.",
        "prompt_spec": (
            '"exec_quote_card" (SPECIALTY — USE ONLY WHEN quoting a named CEO, CFO, or Wall Street analyst from an interview, fireside chat, or earnings call):\n'
            '   props: {"kicker": "CEO SOUNDBITE", "speaker": "Arkady Volozh", "role": "CEO, Nebius Group", "source": "UBS Fireside Chat", "ticker": "NBIS", "quote": "Exact or faithful concise quote here.", "highlightPhrase": "key 4-7 words to highlight"}'
        ),
        "sample_props": {
            "kicker": "CEO SOUNDBITE",
            "speaker": "Arkady Volozh",
            "role": "Founder & CEO, Nebius Group",
            "source": "Institutional Tech Conference",
            "ticker": "NBIS",
            "quote": "AI compute is becoming the defining utility of the next decade, and sovereign-grade GPU infrastructure is still in the very first inning.",
            "highlightPhrase": "still in the very first inning",
        },
    },

    # ── Transparent Overlays & Talking-Head PiP Frames (9 — HEVC Alpha .mov) ──
    {
        "id": "lower_third_stat",
        "label": "Lower-Third Metric Ribbon (Overlay)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 5.5,
        "preview_frame": 56,
        "when_ai_uses": "High-frequency transparent ribbon whenever Tevis drops a quick stat, guidance figure, or multiple on camera.",
        "prompt_spec": (
            '"lower_third_stat" (TRANSPARENT bottom-right Royal Navy & Gold metric ribbon over Tevis\'s talking head — BEST high-frequency graphic whenever Tevis drops a quick stat, guidance figure, margin, valuation multiple, or key fact without cutting away from camera):\n'
            '   props: {"kicker": "DATA CENTER GROWTH", "ticker": "NVDA", "headline": "$35.1B Quarterly Revenue", "badge": "+94% YoY", "subline": "Beat consensus by $2.1B", "sentiment": "gold|bullish|bearish"}'
        ),
        "sample_props": {
            "kicker": "DATA CENTER GROWTH",
            "ticker": "NVDA",
            "headline": "$35.1B Quarterly Revenue",
            "badge": "+94% YoY",
            "subline": "Beat consensus estimates by $2.1B",
            "sentiment": "bullish",
        },
    },
    {
        "id": "checklist_overlay",
        "label": "Floating Checklist (Overlay)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 6.5,
        "preview_frame": 82,
        "when_ai_uses": "2–4 concise pros/cons, bull/bear bullets, or rapid takeaways floating beside Tevis's face.",
        "prompt_spec": (
            '"checklist_overlay" (TRANSPARENT floating glass card beside Tevis\'s face — BEST for 2-4 pros/cons, bull/bear points, or quick takeaways):\n'
            '   props: {"pill": "KEY TAKEAWAYS", "items": [{"text": "Short crisp point (<=6 words)", "positive": true, "delaySec": 0.35}, {"text": "Risk or counterpoint", "positive": false, "delaySec": 1.6}]}'
        ),
        "sample_props": {
            "pill": "KEY TAKEAWAYS",
            "items": [
                {"text": "Record 75.2% Gross Margins", "positive": True, "delaySec": 0.25},
                {"text": "Multi-Year Backlog Visibility", "positive": True, "delaySec": 0.85},
                {"text": "Export Control Headline Risk", "positive": False, "delaySec": 1.45},
            ],
        },
    },
    {
        "id": "drawdown_overlay",
        "label": "Drawdown / Trend Mini-Chart (Overlay)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 5.5,
        "preview_frame": 65,
        "when_ai_uses": "Floating pullback/drawdown or rally breakout mini-chart during volatility commentary.",
        "prompt_spec": (
            '"drawdown_overlay" (TRANSPARENT floating red drawdown or green breakout mini-chart beside Tevis\'s face — BEST for volatility/pullback/rally commentary):\n'
            '   props: {"pill": "MARKET DRAWDOWN", "leftLabel": "Short label", "badgeText": "Short takeaway", "bullish": false}'
        ),
        "sample_props": {
            "pill": "VOLATILITY CHECK",
            "leftLabel": "Peak-to-Trough Pullback",
            "badgeText": "-24% Reset",
            "bullish": False,
        },
    },
    {
        "id": "risk_alert_overlay",
        "label": "Risk / Catalyst Alert Banner (Overlay)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 6.0,
        "preview_frame": 56,
        "when_ai_uses": "Lower-left alert banner when calling out a hidden risk, red flag, regulatory threat, or urgent catalyst date.",
        "prompt_spec": (
            '"risk_alert_overlay" (TRANSPARENT lower-left alert banner over Tevis\'s talking head — BEST when dropping a hidden risk, red flag, regulatory threat, or urgent catalyst date without cutting away from camera):\n'
            '   props: {"kicker": "HIDDEN RISK", "ticker": "NBIS", "headline": "2027 Power Delivery Bottleneck", "detail": "Some contracted megawatts won\'t book revenue until 2028", "severity": "bearish|gold|bullish"}'
        ),
        "sample_props": {
            "kicker": "HIDDEN RISK",
            "ticker": "NBIS",
            "headline": "2027 Power Grid Delivery Bottleneck",
            "detail": "Contracted megawatts depend on utility substation lead times",
            "severity": "bearish",
        },
    },
    {
        "id": "ticker_bug_overlay",
        "label": "Corner Ticker / Position Pill (Overlay)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 5.0,
        "preview_frame": 48,
        "when_ai_uses": "Lightweight top-left broadcast glass ticker pill while Tevis keeps talking on camera.",
        "prompt_spec": (
            '"ticker_bug_overlay" (TRANSPARENT top-left broadcast glass ticker pill over Tevis\'s talking head — BEST for lightweight stock/position callouts while Tevis keeps talking on camera):\n'
            '   props: {"ticker": "NBIS", "price": "$38.40", "change": "+6.2%", "sublabel": "TIER 1 WATCHLIST", "sentiment": "bullish|bearish|gold"}'
        ),
        "sample_props": {
            "ticker": "RKLB",
            "price": "$28.90",
            "change": "+8.4%",
            "sublabel": "TIER 2 RISING",
            "sentiment": "bullish",
        },
    },
    {
        "id": "pip_stat_frame",
        "label": "Talking-Head Window + Hero Stat (PiP)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 72,
        "when_ai_uses": "Tevis talks inside a framed right-hand cutout window while an animated hero stat + metric rows build on the left.",
        "prompt_spec": (
            '"pip_stat_frame" (STAT PANEL BESIDE TEVIS — he stays full-size on camera while one hero stat and 2-3 supporting metrics build next to him. For two outcomes, make one the hero and the other a metric in the same unit, one with + and one with - — BEST when Tevis is passionately breaking down a headline metric/valuation while staying on camera!):\n'
            '   props: {"ticker": "NVDA", "kicker": "DATA CENTER MARGIN", "title": "Industry-Leading Profitability", "heroValue": "75.2%", "heroLabel": "Gross Margin (Q3)", "badge": "+410 bps YoY", "sentiment": "bullish|gold|bearish", "metrics": [{"label": "Operating Margin", "value": "62.4%"}, {"label": "Free Cash Flow", "value": "$16.8B", "highlight": true}, {"label": "Data Center Share", "value": "88%"}], "footerNote": "Source: Q3 FY26 Filing"}'
        ),
        "sample_props": {
            "ticker": "NVDA",
            "kicker": "DATA CENTER MARGIN",
            "title": "Industry-Leading Profitability",
            "heroValue": "75.2%",
            "heroLabel": "Gross Margin (Q3)",
            "badge": "+410 bps YoY",
            "sentiment": "bullish",
            "metrics": [
                {"label": "Operating Margin", "value": "62.4%"},
                {"label": "Free Cash Flow", "value": "$16.8B", "highlight": True},
                {"label": "Data Center Share", "value": "88%"},
            ],
            "footerNote": "Source: Q3 FY26 SEC 10-Q",
        },
    },
    {
        "id": "pip_chart_frame",
        "label": "Talking-Head Window + Live Chart (PiP)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 76,
        "when_ai_uses": "Tevis stays live on camera in the PiP window while an animated Yahoo Finance price chart traces beside him.",
        "prompt_spec": (
            '"pip_chart_frame" (TALKING-HEAD WINDOW FRAME — Tevis talks live inside a framed cutout window on the right while a live Yahoo Finance animated stock price trace + logo + % performance animates around him — BEST when discussing a stock\'s price action without cutting away from Tevis!):\n'
            '   props: {"ticker": "NBIS", "companyName": "Nebius Group", "timeframe": "1Y", "headline": "Repricing on Hyperscaler Deals", "badge": "LIVE CHART", "callout": "Backlog grew 3x while stock pulled back"}'
        ),
        "sample_props": {
            "ticker": "MU",
            "companyName": "Micron Technology",
            "currency": "USD",
            "timeframe": "1Y",
            "headline": "HBM4 Supercycle Repricing",
            "badge": "1Y LIVE CHART",
            "callout": "Memory pricing inflecting higher on AI server demand",
            "pricePoints": [84, 89, 86, 94, 102, 98, 109, 118, 114, 126, 134],
        },
    },
    {
        "id": "pip_bullets_frame",
        "label": "Talking-Head Window + Thesis Cards (PiP)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.5,
        "preview_frame": 82,
        "when_ai_uses": "Tevis stays on camera while 3–4 staggered thesis pillars or catalyst cards light up on the left.",
        "prompt_spec": (
            '"pip_bullets_frame" (TALKING-HEAD WINDOW FRAME — Tevis talks live inside a framed cutout window on the right while 3-4 staggered animated thesis/catalyst takeaway cards light up around him — BEST when Tevis explains 3 reasons, bull/bear points, or thesis pillars while staying on camera!):\n'
            '   props: {"ticker": "SOFI", "kicker": "CORE THESIS", "title": "Why The Market Is Mispricing This", "verdictBadge": "3 KEY DRIVERS", "items": [{"title": "Member Growth", "subtitle": "Up 35% YoY to 10.1M members", "tag": "SCALE"}, {"title": "Fee-Based Mix", "subtitle": "Capital-light revenue surging", "tag": "MARGIN"}, {"title": "Tech Platform", "subtitle": "Galileo + Technisys moat", "tag": "MOAT"}], "footerNote": "Fundamentals of Investing"}'
        ),
        "sample_props": {
            "ticker": "SOFI",
            "kicker": "CORE THESIS",
            "title": "Why The Market Is Mispricing SoFi",
            "verdictBadge": "3 KEY DRIVERS",
            "items": [
                {"title": "Member Growth", "subtitle": "Up 35% YoY to 10.1M members", "tag": "SCALE"},
                {"title": "Fee-Based Mix", "subtitle": "Capital-light loan platform revenue surging", "tag": "MARGIN"},
                {"title": "Tech Platform", "subtitle": "Galileo + Technisys banking rails moat", "tag": "MOAT"},
            ],
            "footerNote": "Fundamentals of Investing",
        },
    },
    {
        "id": "pip_versus_frame",
        "label": "Talking-Head Window + Versus Panel (PiP)",
        "category": "overlay",
        "category_label": "Overlays & PiP",
        "transparent": True,
        "specialty": False,
        "director_selectable": True,
        "default_cap": None,
        "default_duration_sec": 7.0,
        "preview_frame": 76,
        "when_ai_uses": "Tevis stays visible on camera while debating two sides (Strength vs. Risk or Company A vs. B).",
        "prompt_spec": (
            '"pip_versus_frame" (TALKING-HEAD WINDOW FRAME — Tevis stays live on camera in the right cutout window while a crisp Bull-vs-Bear or A-vs-B comparison animates on the left — BEST for keeping Tevis visible while debating two sides):\n'
            '   props: {"kicker": "HEAD-TO-HEAD", "ticker": "NBIS", "title": "Growth vs. Execution Risk", "leftLabel": "STRENGTH", "rightLabel": "RISK", "rows": [{"metric": "Demand", "leftVal": "Sold Out", "rightVal": "Power Grid", "winner": "left"}, {"metric": "Payback", "leftVal": "19 Months", "rightVal": "Upfront CapEx", "winner": "left"}], "footerNote": "Fundamentals of Investing"}'
        ),
        "sample_props": {
            "kicker": "HEAD-TO-HEAD",
            "ticker": "NBIS",
            "title": "Growth Engine vs. Execution Risk",
            "leftLabel": "STRENGTH",
            "rightLabel": "RISK",
            "rows": [
                {"metric": "Demand", "leftVal": "Sold Out", "rightVal": "Power Grid", "winner": "left"},
                {"metric": "Payback", "leftVal": "19 Months", "rightVal": "CapEx Timing", "winner": "left"},
                {"metric": "Balance Sheet", "leftVal": "Net Cash", "rightVal": "Future Debt", "winner": "left"},
            ],
            "footerNote": "Fundamentals of Investing",
        },
    },

    # ── Editorial & Pure-Code Vox-Style Maps (1 flagship) ─────────────────────
    {
        "id": "geo_map_story",
        "label": "Editorial Geo Map & Route Story (Vox-Style)",
        "category": "editorial",
        "category_label": "Editorial & Maps",
        "transparent": False,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 2,
        "default_duration_sec": 8.0,
        "preview_frame": 115,
        "when_ai_uses": "USE ONLY when explaining geographic footprints, global data centers (NBIS), chip fabs (MU/TSMC), launch pads (RKLB), or tariff/supply-chain routes (NVDA).",
        "prompt_spec": (
            '"geo_map_story" (VOX-STYLE EDITORIAL MAP — USE ONLY WHEN explaining geographic footprint, data center campuses, chip fabs, launch pads, or tariff/supply-chain routes; max 2 per video! Pure-code camera pan across vector world/regional map + animated route arcs + callout pins):\n'
            '   props: {"kicker": "GLOBAL FOOTPRINT", "ticker": "NBIS", "title": "Global AI Data Center Buildout", "subtitle": "Low-cost European power meets US hyperscaler demand", "region": "world|us|europe|asia|transatlantic|pacific", "stops": [{"name": "Mäntsälä, Finland", "lat": 60.6, "lon": 25.3, "metric": "75 MW", "tag": "FLAGSHIP", "detail": "Hydro-powered GPU campus", "sentiment": "bullish"}, {"name": "Kansas City, US", "lat": 39.1, "lon": -94.6, "metric": "40 MW", "tag": "US HUB", "detail": "Blackwell colocation cluster", "sentiment": "gold"}], "routes": [{"from": 0, "to": 1, "label": "Sovereign & US Cloud Demand"}], "footerNote": "Pure-code vector map · Fundamentals of Investing"}'
        ),
        "sample_props": {
            "kicker": "GLOBAL FOOTPRINT",
            "ticker": "NBIS",
            "title": "Transatlantic AI Data Center Network",
            "subtitle": "Low-cost European hydro power scaling into US hyperscaler hubs",
            "region": "transatlantic",
            "stops": [
                {
                    "name": "Mäntsälä, Finland",
                    "lat": 60.6,
                    "lon": 25.3,
                    "metric": "75 MW",
                    "tag": "FLAGSHIP DC",
                    "detail": "Heat-recovery hydro GPU campus",
                    "sentiment": "bullish",
                },
                {
                    "name": "Paris, France",
                    "lat": 48.85,
                    "lon": 2.35,
                    "metric": "H200 Cluster",
                    "tag": "EU AI HUB",
                    "detail": "Sovereign enterprise inference",
                    "sentiment": "gold",
                },
                {
                    "name": "New Jersey / US",
                    "lat": 40.7,
                    "lon": -74.2,
                    "metric": "300 MW Pipeline",
                    "tag": "US EXPANSION",
                    "detail": "Next-gen Blackwell buildout",
                    "sentiment": "bullish",
                },
            ],
            "routes": [
                {"from": 0, "to": 1, "label": "EU Cloud Fabric"},
                {"from": 1, "to": 2, "label": "US Hyperscaler Expansion"},
            ],
            "footerNote": "Fundamentals of Investing · Geographic Breakdown",
        },
    },
    {
        "id": "text_behind_head_hook",
        "label": "Big words behind your head",
        "category": "overlay",
        "category_label": "Overlays",
        "transparent": True,
        "specialty": True,
        "director_selectable": True,
        "default_cap": 2,
        "default_duration_sec": 3.0,
        "preview_frame": 36,
        "when_ai_uses": "High-impact 2.5–3.5s cold-open hook or major thesis reveal placing giant bold typography behind Tevis's head.",
        "prompt_spec": (
            '"text_behind_head_hook" (SPECIALTY — 2.5-3.5s giant bold masthead behind Tevis\'s head via RVM depth cutout; max 1-2 per video on intro hook or huge reveal):\n'
            '   props: {"text": "$118B RISK", "subtext": "NVIDIA FILING", "accent": "gold"}'
        ),
        "sample_props": {
            "text": "$118B RISK",
            "subtext": "NVIDIA 10-Q DISCLOSURE",
            "accent": "gold",
        },
    },
]

TEMPLATE_VARIANTS: dict[str, list[dict[str, str]]] = {
    # All upgraded motion graphics default to the new design (`""`), with `classic` preserved as optional fallback.
    "time_rewind": [
        {"id": "", "label": "Rewind Dial (Default)"},
        {"id": "classic", "label": "Classic Ticket"},
    ],
    "news_callout": [
        {"id": "", "label": "Marked Edition (Default)"},
        {"id": "classic", "label": "Classic Browser Card"},
    ],
    "drawdown_overlay": [
        {"id": "", "label": "Move Badge Overlay (Default)"},
        {"id": "classic", "label": "Classic Mini-Chart"},
    ],
    "price_vs_fundamentals": [
        {"id": "", "label": "Paired Change / Thesis (Default)"},
        {"id": "indexed", "label": "Indexed Two-Series (A03)"},
        {"id": "classic", "label": "Classic Divergence"},
    ],
    "ecosystem_flywheel": [
        {"id": "", "label": "Return Loop Flywheel (Default)"},
        {"id": "classic", "label": "Classic Linear Cards"},
    ],
    "stock_price_trace": [
        {"id": "", "label": "Observed Trace (Default)"},
        {"id": "classic", "label": "Classic Price Trace"},
    ],
    "timeline_milestones": [
        {"id": "", "label": "Moving Milestone (Default)"},
        {"id": "classic", "label": "Classic Timeline"},
    ],
    "verdict_gauge": [
        {"id": "", "label": "Conviction Bands (Default)"},
        {"id": "classic", "label": "Classic Gauge"},
    ],
    "catalyst_chart": [
        {"id": "", "label": "Dated Event Pins (Default)"},
        {"id": "classic", "label": "Classic Catalyst Chart"},
    ],
    "stat_hero": [
        {"id": "", "label": "Filing Counter (Default)"},
        {"id": "classic", "label": "Classic Stat Hero"},
    ],
    "agenda_roadmap": [
        {"id": "", "label": "Chapter Index (Default)"},
        {"id": "classic", "label": "Classic Roadmap"},
    ],
    "metric_compare": [
        {"id": "", "label": "Aligned Change (Default)"},
        {"id": "classic", "label": "Classic Metric Compare"},
    ],
    "bull_bear_matrix": [
        {"id": "", "label": "Paired Theses (Default)"},
        {"id": "classic", "label": "Classic Bull vs. Bear"},
    ],
    "valuation_ladder": [
        {"id": "", "label": "Column Focus (Default)"},
        {"id": "classic", "label": "Classic Peer Table"},
    ],
    "scenario_projector": [
        {"id": "", "label": "Equal Cases (Default)"},
        {"id": "classic", "label": "Classic Scenarios"},
    ],
    "exec_quote_card": [
        {"id": "", "label": "Speaker First (Default)"},
        {"id": "classic", "label": "Classic Quote Card"},
    ],
    "checklist_overlay": [
        {"id": "", "label": "Active Check (Default)"},
        {"id": "classic", "label": "Classic Checklist"},
    ],
    "ticker_bug_overlay": [
        {"id": "", "label": "Period Bug (Default)"},
        {"id": "classic", "label": "Classic Ticker Bug"},
    ],
    "pip_chart_frame": [
        {"id": "", "label": "Dated PiP (Default)"},
        {"id": "classic", "label": "Classic PiP Chart"},
    ],
    "pip_versus_frame": [
        {"id": "", "label": "Paired PiP (Default)"},
        {"id": "classic", "label": "Classic PiP Versus"},
    ],
    "geo_map_story": [
        {"id": "", "label": "Numbered Map Key (Default)"},
        {"id": "classic", "label": "Classic Route Map"},
    ],
}

TEMPLATE_BY_ID: dict[str, dict] = {t["id"]: t for t in TEMPLATE_REGISTRY}
VALID_TEMPLATES: set[str] = set(TEMPLATE_BY_ID.keys())
# Designs that follow what he says for as long as he says it.
TALK_ALONG = {t["id"] for t in TEMPLATE_REGISTRY if t.get("max_duration_sec")}
DEFAULT_MAX_SEC = 16.0
OVERLAY_TEMPLATES: set[str] = {t["id"] for t in TEMPLATE_REGISTRY if t["transparent"]}
TEMPLATE_LABELS: dict[str, str] = {t["id"]: t["label"] for t in TEMPLATE_REGISTRY}
DEFAULT_SPECIALTY_CAPS: dict[str, int] = {
    t["id"]: int(t["default_cap"])
    for t in TEMPLATE_REGISTRY
    if t.get("default_cap") is not None
}


def max_seconds(template: str) -> float:
    """The longest this graphic may stay up. His own exhibits stay as long as he placed them."""
    if template == "media_showcase":
        return 45.0
    return float(TEMPLATE_BY_ID.get(template, {}).get("max_duration_sec") or DEFAULT_MAX_SEC)


def get_template_catalog(template_rules: Optional[dict] = None) -> list[dict]:
    """Return full template catalog enriched with effective enabled state, caps & visual variants."""
    rules = template_rules if isinstance(template_rules, dict) else {}
    out: list[dict] = []
    for entry in TEMPLATE_REGISTRY:
        tid = entry["id"]
        rule = rules.get(tid) if isinstance(rules.get(tid), dict) else {}
        enabled = bool(rule.get("enabled", True))
        if "max_per_video" in rule:
            effective_cap = rule["max_per_video"]
        else:
            effective_cap = entry.get("default_cap")
        item = copy.deepcopy(entry)
        item["enabled"] = enabled
        item["max_duration_sec"] = max_seconds(tid)
        item["max_per_video"] = effective_cap
        item["variants"] = copy.deepcopy(TEMPLATE_VARIANTS.get(tid, []))
        out.append(item)
    return out


def get_effective_template_caps(template_rules: Optional[dict] = None) -> dict[str, int]:
    """Resolve effective per-video caps (combining defaults with user overrides)."""
    caps = dict(DEFAULT_SPECIALTY_CAPS)
    if not isinstance(template_rules, dict):
        return caps
    for tid, rule in template_rules.items():
        if tid not in TEMPLATE_BY_ID or not isinstance(rule, dict):
            continue
        if "max_per_video" in rule:
            val = rule["max_per_video"]
            if val is None:
                caps.pop(tid, None)
            else:
                try:
                    caps[tid] = max(1, min(20, int(val)))
                except (TypeError, ValueError):
                    pass
    return caps


def get_disabled_templates(template_rules: Optional[dict] = None) -> set[str]:
    """Return set of template IDs disabled by the user in Motion Studio."""
    if not isinstance(template_rules, dict):
        return set()
    return {
        tid
        for tid, rule in template_rules.items()
        if tid in TEMPLATE_BY_ID and isinstance(rule, dict) and rule.get("enabled") is False
    }


def build_prompt_template_catalog(template_rules: Optional[dict] = None) -> str:
    """Render the numbered AVAILABLE TEMPLATES block for the AI Motion Director prompt."""
    disabled = get_disabled_templates(template_rules)
    caps = get_effective_template_caps(template_rules)
    lines: list[str] = []
    idx = 1
    for entry in TEMPLATE_REGISTRY:
        tid = entry["id"]
        if not entry.get("director_selectable") or not entry.get("prompt_spec"):
            continue
        if tid in disabled:
            continue
        spec = entry["prompt_spec"]
        cap = caps.get(tid)
        if cap is not None and "max " not in spec.lower():
            first_nl = spec.find("\n")
            if first_nl > 0:
                spec = f"{spec[:first_nl]} [max {cap} per video]{spec[first_nl:]}"
        if ((template_rules or {}).get(tid) or {}).get("often_deleted"):
            from cc_edit_lessons import DELETED_NOTE
            head, _, rest = spec.partition("\n")
            spec = f"{head} {DELETED_NOTE}" + (f"\n{rest}" if rest else "")
        lines.append(f"{idx}. {spec}")
        idx += 1
    return "\n".join(lines)
