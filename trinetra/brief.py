"""Brief rendering with `rich`.

commander() = one-screen BLUF.  detailed() = full per-sector INTSUM + bias
coverage-spread + momentum + I&W. Both modes must keep working (invariant #8).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box

from . import analytics
from .config import load_sectors

console = Console()


def _sector_labels() -> dict:
    cfg = load_sectors().get("sectors", {})
    return {key: block.get("label", key) for key, block in cfg.items()}


def _age(published_ts) -> str:
    if not published_ts:
        return "—"
    secs = max(0, int(datetime.now(timezone.utc).timestamp()) - published_ts)
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    return f"{secs // 86400}d"


def _sectors_str(row, labels, short=True) -> str:
    keys = json.loads(row["sectors"] or "[]")
    if not keys:
        return "[dim]unfiled[/dim]"
    if short:
        return ", ".join(labels.get(k, k) for k in keys[:2])
    return ", ".join(labels.get(k, k) for k in keys)


def _indicator_lines(rows):
    lines = []
    for ind in rows:
        if ind["firing"]:
            lines.append(f"[bold red]● FIRING[/bold red] {ind['name']} "
                         f"[red]({ind['hits']}/{ind['threshold']})[/red]")
        else:
            lines.append(f"[green]○[/green] [dim]{ind['name']} "
                         f"({ind['hits']}/{ind['threshold']})[/dim]")
    return "\n".join(lines) if lines else "[dim]no indicators configured[/dim]"


def _filter_caption(since, sector, country, region, labels) -> str:
    bits = [f"since {since}"] if since else ["all time"]
    if sector:
        bits.append(f"sector={labels.get(sector, sector)}")
    if country:
        bits.append(f"country={country}")
    if region and region != "both":
        bits.append(f"region={region}")
    return " · ".join(bits)


# --- commander --------------------------------------------------------------

def commander(conn, since="7d", sector=None, country=None, region=None, top=10):
    labels = _sector_labels()
    arts = analytics.top_articles(conn, since, sector, country, region, top)
    fired = analytics.firing_indicators(conn, country, region)
    moves = analytics.momentum(conn, sector=sector, country=country, region=region)

    caption = _filter_caption(since, sector, country, region, labels)
    console.print(Panel.fit(
        "[bold]TRINETRA — COMMANDER BRIEF[/bold]\n"
        f"[dim]{caption}[/dim]",
        box=box.DOUBLE, border_style="cyan"))

    table = Table(box=box.SIMPLE_HEAVY, expand=True, title="BLUF — Top Items")
    table.add_column("Pri", justify="right", style="bold yellow", width=6)
    table.add_column("Age", justify="right", width=4)
    table.add_column("Sector", style="cyan", width=22, no_wrap=True)
    table.add_column("Src", style="dim", width=16, no_wrap=True)
    table.add_column("Headline")
    if not arts:
        table.add_row("—", "—", "—", "—", "[dim]no items in window[/dim]")
    for a in arts:
        flag = "[red]IN[/red] " if a["region"] == "india" else ""
        table.add_row(f"{a['priority']:.1f}", _age(a["published_ts"]),
                      _sectors_str(a, labels), (a["source"] or "")[:16],
                      flag + a["title"])
    console.print(table)

    n_firing = sum(1 for i in fired if i["firing"])
    console.print(Panel(_indicator_lines(fired),
                  title=f"Indicators & Warning  [bold red]({n_firing} firing)[/bold red]",
                  border_style="red" if n_firing else "green", box=box.ROUNDED))

    risers = [m for m in moves if m["delta"] > 0][:5]
    if risers:
        txt = "  ".join(f"[green]▲[/green] {labels.get(m['sector'], m['sector'])} "
                        f"(+{m['delta']})" for m in risers)
        console.print(Panel(txt, title="Momentum (48h)", border_style="yellow",
                      box=box.ROUNDED))


# --- detailed ---------------------------------------------------------------

def detailed(conn, since="7d", sector=None, country=None, region=None, top=40):
    labels = _sector_labels()
    arts = analytics.top_articles(conn, since, sector, country, region, top)
    spread = analytics.coverage_spread(conn, since, sector, country, region)
    moves = analytics.momentum(conn, sector=sector, country=country, region=region)
    fired = analytics.firing_indicators(conn, country, region)

    caption = _filter_caption(since, sector, country, region, labels)
    console.print(Panel.fit(
        "[bold]TRINETRA — DETAILED INTSUM[/bold]\n"
        f"[dim]{caption} · {len(arts)} items[/dim]",
        box=box.DOUBLE, border_style="cyan"))

    # group articles by their first (primary) sector
    by_sector: dict[str, list] = {}
    for a in arts:
        keys = json.loads(a["sectors"] or "[]") or ["_unfiled"]
        by_sector.setdefault(keys[0], []).append(a)

    for sec_key, items in sorted(by_sector.items(),
                                 key=lambda kv: -max(i["priority"] for i in kv[1])):
        label = labels.get(sec_key, "Unfiled" if sec_key == "_unfiled" else sec_key)
        table = Table(box=box.MINIMAL, expand=True,
                      title=f"[bold]{label}[/bold]  ({len(items)})",
                      title_justify="left")
        table.add_column("Pri", justify="right", style="yellow", width=6)
        table.add_column("Age", justify="right", width=4)
        table.add_column("Src", style="dim", width=18, no_wrap=True)
        table.add_column("Rel", style="dim", width=18, no_wrap=True)
        table.add_column("Headline")
        for a in items:
            ents = json.loads(a["entities"] or "{}")
            flat = [n for names in ents.values() for n in names][:3]
            flag = "[red]IN[/red] " if a["region"] == "india" else ""
            table.add_row(f"{a['priority']:.1f}", _age(a["published_ts"]),
                          (a["source"] or "")[:18], ", ".join(flat)[:18],
                          flag + a["title"])
        console.print(table)

    # coverage spread (bias)
    spread_tbl = Table(box=box.SIMPLE, title="Coverage Spread (bias)",
                       title_justify="left")
    spread_tbl.add_column("Cluster", style="cyan")
    spread_tbl.add_column("Items", justify="right")
    for row in spread:
        spread_tbl.add_row(row["cluster"] or "—", str(row["n"]))
    console.print(spread_tbl)

    # momentum
    mom_tbl = Table(box=box.SIMPLE, title="Momentum (48h vs prior 48h)",
                    title_justify="left")
    mom_tbl.add_column("Sector", style="cyan")
    mom_tbl.add_column("Now", justify="right")
    mom_tbl.add_column("Prev", justify="right")
    mom_tbl.add_column("Δ", justify="right")
    for m in moves:
        arrow = "[green]▲[/green]" if m["delta"] > 0 else (
            "[red]▼[/red]" if m["delta"] < 0 else "·")
        mom_tbl.add_row(labels.get(m["sector"], m["sector"]),
                        str(m["current"]), str(m["previous"]),
                        f"{arrow} {m['delta']:+d}")
    console.print(mom_tbl)

    # I&W
    n_firing = sum(1 for i in fired if i["firing"])
    console.print(Panel(_indicator_lines(fired),
                  title=f"Indicators & Warning  ({n_firing} firing)",
                  border_style="red" if n_firing else "green", box=box.ROUNDED))
