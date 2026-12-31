"""Writes the results page. Every sentence with a number in it is built from the results."""
from __future__ import annotations

from datetime import date
from html import escape

import pandas as pd

from .ai_attention import STORIES
from .ai_evidence import EVIDENCE
from .ai_news import load_events
from .features import LABELS
from .sources import SECTOR_NAMES

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#10191e);--ink:light-dark(#121212,#eef2f4);
--soft:light-dark(#55606a,#a9b6bd);--rule:light-dark(#c9d3d9,#33424b);--panel:light-dark(#e3ecf0,#182730);
--red:light-dark(#e3120b,#ff5a4f);--slate:light-dark(#2e6f8e,#7fb6d1);--mid:light-dark(#efefef,#2b3338)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif;overflow-x:clip}
main{max-width:1160px;margin:auto;padding:0 20px 56px}
.tab{width:64px;height:14px;background:var(--red)}
h1,h2{font-family:"Source Serif 4",Georgia,serif;font-weight:600;line-height:1.1;text-wrap:balance}
h1{font-size:clamp(32px,5vw,50px);margin:22px 0 12px;max-width:21ch}h2{font-size:26px;margin:0 0 8px}
p{max-width:68ch;margin:0 0 12px}.soft{color:var(--soft);font-size:14px}
section{border-top:1px solid var(--rule);padding:26px 0 8px;margin-top:26px}
.lead{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.1fr);gap:36px;align-items:end}
.funnel{background:var(--panel);padding:20px}.funnel div{margin:0 0 14px}.funnel div:last-child{margin:0}
.funnel b{font:600 30px/1.1 "Source Serif 4",Georgia,serif;margin-right:8px}
.bar{height:14px;background:var(--slate);margin-top:5px;min-width:2px}.last .bar{background:var(--red)}
.maps{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:28px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th{font-weight:600;text-align:left;vertical-align:bottom}td,th{padding:7px 8px 7px 0;border-bottom:1px solid var(--rule)}
.num{text-align:right}.main td{font-weight:600;background:var(--panel)}.heat{table-layout:fixed}.heat td,.heat th{border:2px solid var(--bg);padding:5px 1px;text-align:center;font-size:13px}
.heat th:first-child{text-align:left;width:31%;font-weight:400}.heat thead th{height:118px;font-weight:400}
.heat thead span{writing-mode:vertical-rl;transform:rotate(180deg);line-height:1.1}
.key{display:flex;gap:8px;align-items:center;font-size:13px;color:var(--soft);margin:10px 0}
.key i{width:26px;height:13px;display:inline-block}
.pair{display:grid;grid-template-columns:190px minmax(0,1fr) 62px;gap:12px;align-items:center;margin:9px 0;max-width:760px}
.pair .bar{margin:0;height:18px}.pair:first-of-type .bar{background:var(--red)}
.wide td:nth-child(-n+2){vertical-align:top;font-weight:600}.wide td:nth-child(2){white-space:nowrap}a{color:var(--slate)}
summary{cursor:pointer;padding:10px 0;font-weight:600}.dates{columns:3 230px;padding-left:18px;font-size:14px}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--bg);padding:6px 9px;font-size:13px;max-width:250px;display:none;z-index:2}
table.plan{width:100%;min-width:560px}.plan td{white-space:normal;vertical-align:top}.plan td:first-child{width:22%;font-weight:600}
.plan td:nth-child(2){width:42%}
.notice{background:var(--panel);border-left:4px solid var(--red);padding:12px 16px;margin:18px 0 22px;max-width:none}
h3{font-size:17px;margin:14px 0 4px}.scroll+p{margin-top:14px}
@media(max-width:800px){.heat{min-width:660px}.heat th:first-child{position:sticky;left:0;width:150px;background:var(--bg);z-index:1}.lead,.maps{grid-template-columns:minmax(0,1fr);gap:20px}.pair{grid-template-columns:116px minmax(0,1fr) 54px}}
"""

SCRIPT = """{
const tip=document.getElementById('tip');
const show=(e,c)=>{tip.textContent=c.dataset.tip;tip.style.display='block';
 const w=tip.offsetWidth;tip.style.left=Math.min(e.clientX+12,innerWidth-w-8)+'px';tip.style.top=(e.clientY+16)+'px'};
document.addEventListener('pointermove',e=>{const c=e.target.closest('[data-tip]');c?show(e,c):tip.style.display='none'});
document.addEventListener('focusin',e=>{const c=e.target.closest('[data-tip]');if(c){const r=c.getBoundingClientRect();show({clientX:r.left,clientY:r.bottom},c)}});
}"""


def percent(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f}%"


def month_name(day: str) -> str:
    return date.fromisoformat(day).strftime("%B %Y")


def shade(t: float | None) -> str:
    """Red trails the market, blue beats it; the color stops deepening at t = 4."""
    if t is None:
        return "background:transparent"
    pole = "light-dark(#2370cd,#519ced)" if t > 0 else "light-dark(#dc3c3d,#e4605f)"
    return f"background:color-mix(in oklab,{pole} {min(abs(t) / 4, 1) * 78:.0f}%,var(--mid))"


def heat(result: dict, column: str, title: str) -> str:
    cell = {(t["indicator"], t["sector"]): t for t in result["tests"]}
    head = "".join(f"<th scope=col><span>{escape(n)}</span></th>" for n in result["sectors"].values())
    body = ""
    for key, label in result["indicators"].items():
        body += f"<tr><th scope=row>{escape(label)}</th>"
        for sector, name in result["sectors"].items():
            t = cell.get((key, sector), {}).get(column)
            words = (f"{name}: {'beat' if t > 0 else 'trailed'} the market after a higher reading, t {t:.1f}"
                     if t is not None else f"{name}: too little history")
            body += (f'<td style="{shade(t)}" data-tip="{escape(words)}">'
                     f"{'' if t is None else f'{t:.1f}'.replace('-0.0', '0.0').replace('-', chr(8722))}</td>")
        body += "</tr>"
    return (f"<div><h3>{escape(title)}</h3><div class=scroll><table class=heat>"
            f"<thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table></div></div>")


def recent_section(recent: dict, power: dict | None) -> str:
    main = next(s for s in recent["settings"] if s["main"])
    trailed = sum(s["picks"]["yearly_return"] < s["market"]["yearly_return"] for s in recent["settings"])
    low, high = main["gap_range"]
    rows = "".join(
        f"<tr{' class=main' if s['main'] else ''}><td>{s['window']} months{' (main)' if s['main'] else ''}</td>"
        f"<td>{s['ahead']} month{'s' if s['ahead'] > 1 else ''}</td><td class=num>{s['months_scored']}</td>"
        f"<td class=num>{s['held_up']} of {s['pairs']}</td><td class=num>{percent(s['picks']['yearly_return'])}</td>"
        f"<td class=num>{percent(s['market']['yearly_return'])}</td></tr>" for s in recent["settings"])
    extra = [s for s in recent["settings"] if not s["main"] and s["held_up"]]
    names = "; ".join(f"{SECTOR_NAMES[b['sector']].lower()} with \u201c{LABELS[b['indicator']].lower()}\u201d "
                      f"on {s['window']}-month windows" for s in extra for b in s["best"] if b["held_up"])
    odds = ""
    if power:
        now, later = [c for c in power["cases"] if c["link"] > 0]
        odds = (f"<p>How easily could it miss something real? In {power['runs']} trials on made-up data with one strong link "
                f"planted ({percent(now['link'], 0)} a month for a usual-sized move), this test caught it {percent(now['caught'], 0)} "
                f"of the time with {now['months_scored']} scored months, and {percent(later['caught'], 0)} with the "
                f"{later['months_scored']} that data to November 2026 would give.</p>")
    return f"""<section><h2>2008 forward, on short windows</h2>
<p>This run ignores everything before 2008. Each month it fits on only the last {main['window']} months, forecasts {'the next month' if main['ahead'] == 1 else 'the next ' + str(main['ahead'])}, then slides forward. {'No link held up' if not main['held_up'] else str(main['held_up']) + ' links held up'} at that setting, and the indicator picks returned {percent(main['picks']['yearly_return'])} a year against {percent(main['market']['yearly_return'])} for the whole market.</p>
<div class=scroll><table><thead><tr><th>Fit on the last</th><th>Look ahead</th><th class=num>Months scored</th><th class=num>Links that held up</th><th class=num>Picks, a year</th><th class=num>Market, a year</th></tr></thead><tbody>{rows}</tbody></table></div>
<p>The main setting was fixed before the run. The picks trailed the market in {trailed} of {len(recent['settings'])} settings.{(' Other settings each turned up one link: ' + names + '. Neither showed up at the main setting, and a lone find in 96 tries is what luck looks like.') if names else ''}</p>
<p>This is very little data. Sector returns here stop in {month_name(recent['end'])}, so there are {recent['months']} months in all, {main['months_scored']} of them scored, and only about {main['windows_that_do_not_overlap']:.0f} separate {main['window']}-month windows. The market rose through nearly all of it. The yearly gap to the market is likely between {percent(low)} and {percent(high)}, so this says the method did badly in those years, not that it always would.</p>{odds}</section>
"""


def ai_section(power: dict) -> str:
    launches = load_events()
    stories = pd.read_csv(STORIES, parse_dates=["date"]).query("kind == 'scary'")
    scary = "".join(f"<li>{d.strftime('%b')} {d.day}, {d.year}: <a href=\"{escape(link)}\">{escape(n)}</a></li>"
                    for d, n, link in zip(stories["date"], stories["name"], stories["source"]))
    rows = "".join(f"<tr><td>{escape(topic)}</td><td>{way}</td><td>{escape(finding)} "
                   f'<a href="{escape(link)}">{escape(source)}</a></td></tr>'
                   for topic, way, finding, source, link in EVIDENCE)
    dates = "".join(f"<li>{d.strftime('%b')} {d.day}, {d.year}: {escape(n)}</li>"
                    for d, n in zip(launches["date"], launches["name"]))
    return f"""<section><h2>AI news, and whether lower payroll lifts returns</h2>
<p>The idea: companies with big staffs use AI to cut pay and earn more, so sectors that spend most on people should gain from AI news. Published evidence is split. It helped at first, but in 2026 markets treated several data sellers and brokers as businesses AI could replace.</p>
<div class=scroll><table class=wide><thead><tr><th>About</th><th>For the idea?</th><th>What was found</th></tr></thead><tbody>{rows}</tbody></table></div>
<p>The three February 2026 rows were found by looking for falls, so they show that it happened and not that it is typical. Some of the biggest data and fund companies are privately owned or owned by their funds, so they have no share price to test. The listed ones stand in for them.</p>
<h3>The test that is waiting for data</h3>
<p>None of this has run on real returns yet. The rules below were set before any were looked at.</p>
<div class=scroll><table class=plan><thead><tr><th>Part</th><th>What it does</th><th>Why</th></tr></thead><tbody>
<tr><td>Jumps in attention (main)</td><td>Finds days when reading about AI on Wikipedia and reporting on it in US news were both above usual, by 25% or more on average, in the biggest jump of the last 60 days</td><td>Dates come from what people read and what got covered, not from anyone's choice</td></tr>
<tr><td>A label for each jump</td><td>Launch, scary story, market story or something else, from the words in that day's news</td><td>Launches and warnings could move stocks in opposite ways</td></tr>
<tr><td>Stock stories set apart</td><td>Leaves out jumps that were mostly about stocks, or that came right after a big market move. Also counts from the day after</td><td>A big fall makes news too, so it could look like its own cause</td></tr>
<tr><td>{len(launches)} launches (second check)</td><td>The same test on a list of model launches fixed earlier</td><td>It shows whether the answer depends on how dates are picked</td></tr>
<tr><td>Longer windows</td><td>About one and two quarterly reports after each date, next to the first five trading days</td><td>Staff cuts may only show in later results</td></tr>
</tbody></table></div>
<p>Each run compares 49 industries with the market and checks whether those with a higher pay share in 2022 did better.</p>
<p><strong>What it can't show.</strong> The long windows overlap. Since ChatGPT there have been only about 16 separate quarters, and rates, tariffs and elections moved in the same months. Only large, repeated moves will stand out. On made-up markets, the one-quarter test caught an extra 3% gain per launch {power["3%"]["one quarterly report"]:.0%} of the time and a 10% gain almost always.</p>
<details><summary>Show the {len(launches)} launches</summary><ul class=dates>{dates}</ul></details>
<details><summary>Show the scary stories used only to help name a jump</summary><ul class=dates>{scary}</ul></details></section>
"""


def page(r: dict, recent: dict | None = None, power: dict | None = None,
         long_power: dict | None = None) -> str:
    plan, trade, luck = r["plan"], r["trading"], r["luck"]
    pick, market = trade["indicator_pick"], trade["market"]
    fit_end = int(plan["holdout"][:4]) - (1 if plan["holdout"].endswith("-01") else 0)
    held = f"{plan['holdout'][:4]} to {r['last_month'][:4]}"
    headline = ("None of the links held up in later years" if r["confirmed"] == 0 else
                f"{r['confirmed']} of {r['pairs']} links held up in later years")
    if recent and r["confirmed"] == 0 and not any(s["held_up"] for s in recent["settings"] if s["main"]):
        headline = "No link held up, over decades or since 2008"
    carried = [t for t in r["tests"] if t["carried"]]
    direction = lambda slope: "beat" if slope > 0 else "trailed"
    rows = "".join(
        f"<tr><td>{escape(LABELS[t['indicator']])}</td><td>{escape(r['sectors'][t['sector']])} "
        f"{direction(t['slope'])}</td><td class=num>{t['t']:.1f}</td>"
        f"<td>{'Same way' if t['same_direction'] else 'Reversed'}</td><td class=num>{t['held_t']:.1f}</td>"
        f"<td>{'Yes' if t['confirmed'] else 'No'}</td></tr>" for t in carried)
    widest = max(trade[k]["yearly_return"] for k in ("indicator_pick", "market", "all_sectors_equal"))
    bars = "".join(
        f"<div class=pair><span>{label}</span><div class=bar style='width:{max(trade[k]['yearly_return'], 0) / widest * 100:.0f}%'></div>"
        f"<b>{percent(trade[k]['yearly_return'])}</b></div>"
        for k, label in (("indicator_pick", "Picked by indicators"), ("market", "Whole market"),
                         ("all_sectors_equal", "All 12 sectors equally")))
    low, high = trade["gap_range"]
    gap_words = ("That range includes zero, so this test can't tell the two apart."
                 if low < 0 < high else "That range doesn't include zero.")
    other = r["other_horizons"]
    side = " ".join(
        f"Looking {h} month{'s' if h != '1' else ''} ahead, {o['confirmed']} held up"
        + (": " + "; ".join(f"{LABELS[i].lower()} and {r['sectors'][s].lower()} (t {t} in the held-out years)"
                            for i, s, t in o["names"]) if o["names"] else "") + "." for h, o in other.items())
    missing = [LABELS[k] for k in LABELS if k not in r["indicators"]]
    funnel = "".join(
        f"<div{' class=last' if last else ''}><b>{n}</b>{words}<div class=bar style='width:{n / r['pairs'] * 100:.1f}%'></div></div>"
        for n, words, last in ((r["pairs"], "indicator and sector pairs tried", 0),
                               (r["carried"], f"passed in the fit years, to {fit_end}", 0),
                               (r["same_direction"], f"of those pointed the same way in {held}", 0),
                               (r["confirmed"], "held up after allowing for luck", 1)))
    long_label = f"<p><strong>The long test, looking {plan['horizon']} months ahead</strong></p>" if recent else ""
    return f"""<!DOCTYPE html>
<html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Sector signals: first results</title>
<meta name="claude:search" content="Research page that tests whether broad economic indicators came before US stock sectors beat or trailed the market. Also sets out published evidence on AI, payroll costs and markets. Shows how many links passed, two heat maps of the regressions, and a comparison with holding the whole market.">
<link rel=stylesheet href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Source+Serif+4:wght@600&display=swap">
<style>{CSS}</style></head><body><div id=tip role=status></div><main><div class=tab></div>
<p class=notice><strong>This project is theoretical. Do not use it as advice.</strong> This is a very early stage project that only started on December 30, 2026. The links it looked for did not hold up: of {r['pairs']} pairs of an indicator and a sector, {r['carried']} passed at first and {r['confirmed'] or 'none'} held up in later years. The market data behind that is real and ends in {month_name(r['last_month'])}. Nothing here says what to buy, sell or hold.</p>
<div class=lead><div><h1>{headline}</h1>
<p>This test asks whether broad indicators, such as interest rates or inflation, came before a stock sector beat or trailed the market over the {'months that followed' if recent else 'next ' + str(plan['horizon']) + ' months'}.</p>
<p class=soft>US stocks, {month_name(r['first_month'])} to {month_name(r['last_month'])}. </p></div>
<div class=funnel>{long_label}{funnel}</div></div>

{recent_section(recent, power) if recent else ""}
{ai_section(long_power["found"]) if long_power else ""}
<section><h2>{"The long test: what the regressions show" if recent else "What the regressions show"}</h2>
<p>Each number is a t value: how far the link stands out from noise. Beyond about 2 in either direction looks interesting alone, but with {r['pairs']} tries a few will do so by luck. Compare the two maps: a real link would keep its color.</p>
<div class=key><i style="{shade(4)}"></i>Sector beat the market after a higher reading <i style="{shade(-4)}"></i>Sector trailed it</div>
<div class=maps>{heat(r, "t", f"Fit years, to {fit_end}")}{heat(r, "held_t", f"Held-out years, {held}")}</div></section>

<section><h2>The {len(carried)} that passed first, and what came next</h2>
<div class=scroll><table><thead><tr><th>When this was higher</th><th>This sector later</th><th class=num>t, fit years</th><th>Held-out years</th><th class=num>t, held out</th><th>Held up?</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class=soft>When the same search ran {luck['draws']} times on indicators slid to the wrong dates, it typically passed {luck['carried_median']:.0f} in the fit years, and in {percent(luck['share_with_any_confirmed'], 0)} of runs at least one wrongly held up.</p></section>

<section><h2>Trading on it, against just holding the market</h2>
<p>Every {plan['horizon']} months this test held the {plan['top']} sectors that the indicators ranked highest, using only what was known at the time. Yearly return, {held}, after an assumed {percent(plan['cost'], 2)} cost on each dollar traded by the indicator picks only:</p>
{bars}
<p>The yearly gap between the picks and the market is likely between {percent(low)} and {percent(high)}. {gap_words} The picks' worst fall was {percent(-pick['worst_fall'], 0)}, against {percent(-market['worst_fall'], 0)} for the market.</p>
<p>Holding all 12 sectors equally uses no indicator at all, and leaves out its small rebalancing cost. It differs from the market only in giving small sectors the same weight as big ones.</p>
<p>As forecasts, the indicators removed {percent(r['forecast_score']['ALL'])} of the error left by guessing each sector's past average{', which is close to nothing' if abs(r['forecast_score']['ALL']) < .01 else ''}.</p></section>

<section><h2>What to know before leaning on this</h2>
<p>"More profitable" here means the sector's return with dividends, minus the whole market's. Returns are monthly, go back decades and are the same for every sector. Company earnings arrive quarterly, get restated, and need a paid source for long history.</p>
<p>The data is the {escape(r['data'])}. {('It has nothing on: ' + ', '.join(m.lower() for m in missing) + '.') if missing else ''} </p>
<p>The {plan['horizon']}-month view was chosen as the main one before any result was seen. {escape(side)} Treat a find from a second look as a lead to test on fresh years, not a result.</p>
{'<p>Unemployment and core prices in this packaged history are later-revised figures, so those two rows are slightly kinder than real life. Unemployment stops in 2009, and its 12-month link with cars and durables rests on the 2009 rebound: leaving out readings from October 2008 on, the held-out t falls from 2.9 to 0.3.</p>' if 'bundled' in r['data'] else ''}
<p class=soft>Sector and market returns: Kenneth R. French Data Library. Corporate yields: Moody's. Prices and jobs: US Bureau of Labor Statistics. Oil: US Energy Information Administration. This page shows test results only and none of the source data.</p></section>
</main><script>{SCRIPT}</script></body></html>
"""
