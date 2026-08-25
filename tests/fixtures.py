"""Decks in the shape the client posts:

    { "slideCount": n, "theme": "…", "slides": [ { "id": 1, "html": "…" } ] }
"""

THEME = """
*{margin:0;padding:0;box-sizing:border-box}body{margin:0}
:root{--bg:#141518;--ink:#F1F0EC;--accent:#E86A33}
.slide{width:1920px;height:1080px;overflow:hidden;position:relative;
background:var(--bg);color:var(--ink);font-family:sans-serif;padding:110px 100px}
@media (prefers-reduced-motion:reduce){*{animation-duration:.01ms!important}}
@keyframes rise{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
.rise{animation:rise .5s .05s ease both}
h1{font-size:104px;color:var(--ink)}
.chrome{position:absolute;left:100px;bottom:48px;color:var(--accent)}
"""

ALT_THEME = THEME.replace("#141518", "#FBFAF8").replace("#F1F0EC", "#1A1B1D")


def slide(n: int, label: str = "Slide") -> str:
    # The heading sits inside .rise, so it is invisible until the reveal
    # finishes — the case that makes an un-frozen capture come out blank.
    return (
        f'<div class="slide"><h1 class="rise">{label} {n}</h1>'
        f'<div class="chrome">deck &middot; {n:02d}</div></div>'
    )


def deck(count: int = 2, theme: str = THEME, ids: bool = True) -> dict:
    """The canonical payload: deck-level theme, slides as {id, html}."""
    return {
        "title": "Q3 Review · Halden!",
        "slideCount": count,
        "theme": theme,
        "slides": [
            {"id": i + 1, "html": slide(i + 1)} if ids else {"html": slide(i + 1)}
            for i in range(count)
        ],
    }


def legacy_deck(count: int = 2) -> dict:
    """The older per-slide-theme shape the Next.js export call still sends."""
    return {
        "title": "legacy",
        "slides": [{"html": slide(i + 1), "theme": THEME} for i in range(count)],
    }


def mixed_deck() -> dict:
    """A deck caught mid-restyle: a per-slide theme overriding the deck theme."""
    return {
        "title": "mixed",
        "slideCount": 3,
        "theme": THEME,
        "slides": [
            {"id": 1, "html": slide(1, "Dark")},
            {"id": 2, "html": slide(2, "Light"), "theme": ALT_THEME},
            {"id": 3, "html": slide(3, "Dark again")},
        ],
    }
