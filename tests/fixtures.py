"""A miniature deck in the same shape the lab produces: a fixed 1920x1080
canvas, a staggered `rise` reveal that starts at opacity 0, and one slide per
`<section class="slide">`."""

THEME = """<style>
*{margin:0;padding:0;box-sizing:border-box}body{margin:0}
:root{--bg:#141518;--ink:#F1F0EC;--accent:#E86A33}
.slide{width:1920px;height:1080px;overflow:hidden;position:relative;
background:var(--bg);color:var(--ink);font-family:sans-serif;padding:110px 100px}
@media (prefers-reduced-motion:reduce){*{animation-duration:.01ms!important}}
@keyframes rise{from{opacity:0;transform:translateY(20px)}to{opacity:1;transform:none}}
.r1{animation:rise .55s .05s ease both}
h1{font-size:104px;color:var(--ink)}
.chrome{position:absolute;left:100px;bottom:48px;color:var(--accent)}
</style>"""

ALT_THEME = THEME.replace("#141518", "#FBFAF8").replace("#F1F0EC", "#1A1B1D")


def slide(n: int, label: str = "Slide") -> str:
    # The heading sits inside .r1, so it is invisible until the reveal finishes —
    # exactly the case that makes an un-frozen capture come out blank.
    return (
        f'<section class="slide"><h1 class="r1">{label} {n}</h1>'
        f'<div class="chrome">deck &middot; {n:02d}</div></section>'
    )


def deck(count: int = 2, theme: str = THEME) -> dict:
    return {
        "title": "Q3 Review · Halden!",
        "slides": [{"html": slide(i + 1), "theme": theme} for i in range(count)],
    }


def mixed_deck() -> dict:
    """A deck caught mid-restyle: two stylesheets in one deck, which the parent
    app can legitimately produce (per-slide theme binding)."""
    return {
        "title": "mixed",
        "slides": [
            {"html": slide(1, "Dark"), "theme": THEME},
            {"html": slide(2, "Light"), "theme": ALT_THEME},
            {"html": slide(3, "Dark again"), "theme": THEME},
        ],
    }
