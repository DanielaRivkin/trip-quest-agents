"""Builds the page for Noa: the four results as one HTML file that opens in any browser.

No AI here. It only reads the files in outputs/ and the data of the quest.

Usage, from the root of the repo:
  python your_solution/yourProjectCode/tools/make_page.py
Writes your_solution/trip-page/index.html
"""
import re
import sys
from datetime import date
from html import escape
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_plan import ROOT, check  # noqa: E402
from compare_destinations import WORLD, compare, v  # noqa: E402
from desk import RELAX_NAMES  # noqa: E402

DATA = ROOT / "instructions_and_data"
OUTPUTS = ROOT / "your_solution" / "outputs"
PAGE = ROOT / "your_solution" / "trip-page" / "index.html"
HOTELS = {h["id"]: h for h in v.load(DATA / "data" / "hotels.json")}
RIDES = {t["id"]: t for t in v.load(DATA / "data" / "transport.json")}
CITIES = {k: d["name"] for k, d in v.load(DATA / "data" / "rules.json")["destinations"].items()}
WEEKDAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]
MONTHS = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]
KINDS = {"nature": "טבע", "culture": "תרבות", "relax": "רוגע", "nightlife": "חיי לילה", "food": "ארוחה"}
AGENTS = {"travel_agent": "סוכן הנסיעות", "budget": "תקציב ויעדים", "itinerary": "מתכנן המסלול", "advocate": "נציג המטיילים"}
ACTIONS = {"propose": "הצעה", "veto": "פסילה", "revise": "תיקון", "approve": "אישור", "escalate": "פנייה לנועה"}
NIS = 'ש"ח'
PACKAGE = r"[A-Z]{3}(?:-PART)?-T\d-L\d"
PACKAGE_HOTELS = {}  # package code: the hotels in it, for the scenario on the page


def money(amount):
    return f"{amount:,} {NIS}"


def hotel(hotel_id):
    return HOTELS[hotel_id]["name"].split(" - ")[0]


def clean(text):
    """The agents' text as it is, with hotel names instead of ids and with readable dates and sums."""
    text = re.sub(r"(מלון(?: השקט)? )(H-[A-Z]{3}-\d)", lambda m: m[1] + hotel(m[2]).removeprefix("מלון "), text)
    text = re.sub(r"(?:(?<!\w)([בלמ])-)?(H-[A-Z]{3}-\d)", lambda m: (m[1] or "") + hotel(m[2]), text)
    text = re.sub(rf" \({PACKAGE}\)|(?<=,) {PACKAGE},", "", text)
    text = re.sub(rf"(?:([בלמ])-)?(?:החבילה )?({PACKAGE})",
                  lambda m: f"{'ה' if not m[1] else m[1]}חבילה עם {PACKAGE_HOTELS.get(m[2], m[2])}", text)
    text = re.sub(r"(\d{4})-(\d\d)-(\d\d)", lambda m: f"{int(m[3])}.{int(m[2])}.{m[1]}", text)
    text = re.sub(r"(?<![\d.,])\d{4,6}(?![\d.,]*\d)", lambda m: f"{int(m[0]):,}", text)
    return re.sub(r"(?<=\s)-[\d,]*\d", lambda m: f'<bdi dir="ltr">{m[0]}</bdi>', escape(text, quote=False))


def day_name(iso):
    d = date.fromisoformat(iso)
    return f"{'שבת' if d.weekday() == 5 else 'יום ' + WEEKDAYS[d.weekday()]}, {d.day} ב{MONTHS[d.month - 1]}"


def times(start, end):
    return f'<bdi dir="ltr">{start}–{end}</bdi>'


def join(names):
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} ו{names[-1]}"


def matrix(plan, names):
    going = plan["traveler_ids"]
    head = "".join(f'<th class="who" scope="col">{names[i]}</th>' for i in going)
    cols = '<col class="c-time"><col>' + '<col class="c-who">' * len(going)
    body = []
    for day in plan["days"]:
        rows = [(RIDES[t["transport_id"]]["depart"], "ride", RIDES[t["transport_id"]]["arrive"],
                 RIDES[t["transport_id"]]["name"], "נסיעה", RIDES[t["transport_id"]]["price_pp"], t["traveler_ids"])
                for t in plan["transport"] if t["date"] == day["date"]]
        for item in day["items"]:
            a = WORLD.acts[item["activity_id"]]
            rows.append((item["start"], "meal" if a["category"] == "food" else "do", item["end"], a["name"],
                         KINDS[a["category"]], a["price_pp"], item["traveler_ids"]))
        body.append(f'<tr class="day"><th scope="rowgroup" colspan="{len(going) + 2}">{day_name(day["date"])}</th></tr>')
        for start, css, end, name, kind, price, who in sorted(rows, key=lambda r: (r[0], r[2])):
            marks = "".join(
                f'<td class="who {"on" if i in who else "off"}" data-col="{i}"><span class="mark"></span>'
                f'<span class="sr">{"כן" if i in who else "לא"}</span></td>' for i in going)
            cost = f"{money(price)} לאדם" if price else "בלי תשלום"
            body.append(f'<tr class="{css}" data-who="{" ".join(who)}"><td class="time num">{times(start, end)}</td>'
                        f'<td><span class="name">{escape(name, quote=False)}</span>'
                        f'<small><span class="t">{times(start, end)}, </span>{kind}, {cost}</small></td>{marks}</tr>')
    people = '<button type="button" data-person="" aria-pressed="true">כולם</button>' + "".join(
        f'<button type="button" data-person="{i}" aria-pressed="false">{names[i]}</button>' for i in going)
    return (f'<h3>מי עושה מה</h3><div class="people" role="group" aria-label="להדגיש מטייל">{people}</div>'
            f'<table class="matrix"><colgroup>{cols}</colgroup><thead><tr><th class="time" scope="col">שעה</th>'
            f'<th scope="col">פעילות</th>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>')


def costs(scenario, plan, result, names):
    ceilings = {t["id"]: t["personal_budget_ils"] for t in scenario["travelers"]}
    rooms = {i: (hotel(stay["hotel_id"]), "חדר ליחיד" if len(room["traveler_ids"]) == 1 else
                 "עם " + join([names[j] for j in room["traveler_ids"] if j != i]))
             for stay in plan["lodging"] for room in stay["rooms"] for i in room["traveler_ids"]}
    rows = "".join(
        f'<tr><th scope="row">{names[i]}</th><td class="num">{money(amount)}'
        f'{f" מתוך תקרה של {money(ceilings[i])}" if ceilings[i] else ""}</td>'
        f'<td>{escape(rooms[i][0], quote=False)}, {rooms[i][1]}</td></tr>'
        for i, amount in result["costs"]["per_traveler"].items())
    return ('<h3>כמה כל אחד עולה, ואיפה ישנים</h3><table><thead><tr><th scope="col">מי</th><th scope="col">עלות</th>'
            f'<th scope="col">לינה</th></tr></thead><tbody>{rows}</tbody></table>')


def tradeoffs(plan, names):
    first, rest = [], []
    for t in plan["tradeoffs"]:
        reason, _, comparison = t["reason"].partition("ההשוואה המלאה:")
        who = t.get("traveler_ids") or [t["traveler_id"]] if t.get("traveler_id") or t.get("traveler_ids") else []
        title = " ו".join(names[i] for i in who[-2:]) if who else "כל הקבוצה"
        title = ", ".join([*(names[i] for i in who[:-2]), title])
        if comparison:
            items = "".join(f"<li>{clean(c.strip())}</li>" for c in comparison.split(" | "))
            first.append(f'<h3>איך נבחר היעד</h3><p>{clean(reason.strip())}</p><ul>{items}</ul>')
            continue
        rest.append(f'<li data-for="{" ".join(who)}"><b>{title}:</b> {clean(t["issue"])}. '
                    f'{clean(t["decision"])}.<span class="why">{clean(t["reason"])}</span></li>')
    return (f'<h3>על מה ויתרנו, ולמה</h3><ul class="wishes">{"".join(rest)}</ul>'
            '<p class="none" hidden>אין ויתור שרשום על שם המטייל הזה.</p>' + "".join(first))


def plan_article(scenario, plan, names, article_id, hidden=False):
    result = check(scenario, plan)
    if result["hard_violations"]:
        sys.exit(f"{article_id}: the plan breaks a rule, so there is no page: {result['hard_violations']}")
    rides = "".join(f'<dt>{"הלוך" if RIDES[t["transport_id"]]["direction"] == "outbound" else "חזור"}</dt>'
                    f'<dd>{escape(RIDES[t["transport_id"]]["name"], quote=False)}, {day_name(t["date"])}, '
                    f'{times(RIDES[t["transport_id"]]["depart"], RIDES[t["transport_id"]]["arrive"])}</dd>'
                    for t in plan["transport"])
    stays = join([hotel(s["hotel_id"]) for s in plan["lodging"]])
    home = [names[t["id"]] for t in scenario["travelers"] if t["id"] not in plan["traveler_ids"]]
    staying = f"<dt>מי לא נוסע</dt><dd>{join(home)}</dd>" if home else ""
    return (f'<article id="{article_id}"{" hidden" if hidden else ""}><dl class="facts">{staying}{rides}'
            f'<dt>לינה</dt><dd>{escape(stays, quote=False)}</dd></dl>{matrix(plan, names)}'
            f'{costs(scenario, plan, result, names)}{tradeoffs(plan, names)}</article>')


def story_of_the_run(trace):
    """Every veto next to the fix that answered it, and then the whole log."""
    track = lambda e: (re.match(r"\[.*?\]", e["summary"]) or [""])[0]  # noqa: E731
    fixes = []
    for n, e in enumerate(trace):
        if e["action"] != "veto":
            continue
        fix = next((f for f in trace[n + 1:] if f["action"] == "revise" and f["agent"] != "travel_agent"
                    and track(f) == track(e)), None)
        fixes.append(f'<div class="fix"><p><span class="no">{AGENTS[e["agent"]]}: פסילה.</span> {clean(e["summary"])}</p>'
                     + (f'<p><span class="yes">{AGENTS[fix["agent"]]}: תיקון.</span> {clean(fix["summary"])}</p>' if fix else "")
                     + "</div>")
    log = "".join(f'<li><b>{AGENTS[e["agent"]]}, {ACTIONS[e["action"]]}:</b> {clean(e["summary"])}</li>' for e in trace)
    return (f'<h3>מה הצוות פסל ותיקן</h3>{"".join(fixes) or "<p>לא הייתה פסילה.</p>"}'
            f'<details><summary>יומן הריצה המלא, {len(trace)} צעדים</summary><ol class="log">{log}</ol></details>')


def section(sid):
    scenario, plan = v.load(DATA / "scenarios" / f"{sid}.json"), v.load(OUTPUTS / f"trip_plan_{sid}.json")
    trace = v.load(OUTPUTS / f"trace_{sid}.json")
    names = {t["id"]: t["name"] for t in scenario["travelers"]}
    PACKAGE_HOTELS.clear()
    for d in compare(scenario)["destinations"].values():
        for group in filter(None, (d, d.get("without_blocked_travelers"))):
            for row in group["packages"]:
                stays = group["lodging_options"][row["package_id"].split("-")[-1]]["lodging"]
                PACKAGE_HOTELS[row["package_id"]] = join([hotel(s["hotel_id"]) for s in stays])
    start, end = (date.fromisoformat(scenario["trip"][k]) for k in ("start_date", "end_date"))
    when = f"{start.day} עד {end.day} ב{MONTHS[end.month - 1]} {end.year}"
    title = scenario["title"].split(": ")[-1]
    story = f'<p class="soft">{escape(scenario["story"], quote=False)}</p>'
    if plan["status"] == "feasible":
        total, budget = plan["budget"]["total"], scenario["group_budget_ils"]
        question = plan.get("question_for_human")
        body = (f'<h2>{CITIES[plan["destination"]]}, {when}</h2><p class="lead">התוכנית מוכנה. היא עולה {money(total)} מתוך '
                f'{money(budget)}, ואין בה הפרה של אף כלל.</p>{story}'
                + (f'<div class="ask"><h3>שאלה לנועה</h3><p>{clean(question)}</p></div>' if question else "")
                + plan_article(scenario, plan, names, f"{sid}-plan"))
    else:
        intro, *parts = re.split(r"\((?:\d|[א-ג])\) ", plan["question_for_human"])
        parts = [re.sub(r"[;?]?\s*(או)?\s*$", "", p.strip()) for p in parts]
        options = plan["alternatives"]
        in_order = len(parts) == len(options) and all(
            str(o["budget"]["total"]) in text.replace(",", "") for o, text in zip(options, parts))
        if not in_order:  # the question isn't a list in the order of the plans: show it whole
            intro, parts = plan["question_for_human"], [""] * len(options)
        buttons = "".join(
            f'<button type="button" data-plan="{sid}-{n}" aria-pressed="{"true" if n == 1 else "false"}">'
            f'<b>{n}. {CITIES[o["destination"]]}, {RELAX_NAMES[o["relaxes"][0]]}</b>{clean(text)}</button>'
            for n, (o, text) in enumerate(zip(options, parts), 1))
        reasons = "".join(f"<li>{clean(c)}</li>" for c in plan["violated_constraints"])
        body = (f'<h2>אי אפשר לעמוד בכל הדרישות</h2><p class="lead">הצוות עצר ושואל את נועה, במקום להמציא פתרון. '
                f'התאריכים: {when}.</p>{story}<ul>{reasons}</ul>'
                f'<div class="ask"><h3>{clean(re.sub(":$", "?", intro.strip()))}</h3><div class="options">{buttons}</div></div>'
                + "".join(plan_article(scenario, o, names, f"{sid}-{n}", n > 1) for n, o in enumerate(options, 1)))
    return title, f'<section id="scenario-{sid}" role="tabpanel" aria-label="{title}">{body}{story_of_the_run(trace)}</section>'


def main():
    sids = ("s1", "s2", "s3", "s4")
    built = {sid: section(sid) for sid in sids}
    tabs = "".join(f'<button type="button" role="tab" data-open="{sid}" aria-controls="scenario-{sid}">{title}</button>'
                   for sid, (title, _) in built.items())
    page = (Path(__file__).with_name("page_template.html").read_text(encoding="utf-8")
            .replace("{{TABS}}", tabs).replace("{{FIRST}}", sids[0])
            .replace("{{SECTIONS}}", "\n".join(html for _, html in built.values())))
    PAGE.parent.mkdir(exist_ok=True)
    PAGE.write_text(page, encoding="utf-8", newline="\n")
    print(f"{PAGE.relative_to(ROOT).as_posix()}: {len(page.encode('utf-8')) // 1024} KB")


if __name__ == "__main__":
    main()
