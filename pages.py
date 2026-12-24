"""The HTML of every page. Texts come from texts.py, values are escaped by web.tpl."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

import purchases
import rules
from i18n import LANGUAGES, Language
from web import Request, Safe, tpl, with_query

ICONS = {
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "back": '<path d="M9 7l-5 5 5 5M4 12h11a5 5 0 0 1 0 10h-2"/>',
    "cross": '<path d="M7 7l10 10M17 7L7 17"/>',
    "paper": '<path d="M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
}
MARKS = {"approved": "check", "returned": "back", "refused": "cross"}


@dataclass
class Context:
    """What every page needs to know about the visit in progress."""

    req: Request
    conn: object
    t: Language
    people: dict[int, rules.Person]
    me: rules.Person
    now: datetime

    @property
    def today(self) -> date:
        return self.now.date()


def icon(name: str) -> Safe:
    return Safe(f'<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>')


def face(person: rules.Person) -> Safe:
    initials = "".join(word[0] for word in person.name.split()[:2])
    return tpl('<span class="face face-{n}" aria-hidden="true">{i}</span>', n=person.id % 5, i=initials)


def csrf(ctx: Context) -> Safe:
    return tpl('<input type="hidden" name="_csrf" value="{v}">', v=ctx.req.csrf_token())


def layout(ctx: Context, title: str, body: Safe, current: str = "", message: str = "") -> Safe:
    t = ctx.t
    links = [
        tpl('<a href="{h}"{c}>{l}</a>', h=href, l=t(key), c=Safe(' aria-current="page"') if key == current else "")
        for href, key in (("/", "nav.board"), ("/new", "nav.new"), ("/done", "nav.done"))
    ]
    languages = [
        tpl('<a href="{h}" lang="{c}" title="{n}"{a}>{u}</a>', h=with_query(ctx.req.path, lang=code), c=code,
            n=name, u=code.upper(), a=Safe(' aria-current="true"') if code == t.code else "")
        for code, name in LANGUAGES.items()
    ]
    choices = [
        tpl('<button name="person" value="{id}">{f}<span>{n}<small>{r}</small></span></button>',
            id=person.id, f=face(person), n=person.name, r=t("role." + person.role))
        for person in ctx.people.values() if person.id != ctx.me.id
    ]
    message = message or ctx.req.session.pop("message", "")
    return tpl(
        """<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Orvane</title>
<link rel="icon" href="/static/icon.svg">
<link rel="stylesheet" href="/static/base.css">
<link rel="stylesheet" href="/static/app.css">
<script src="/static/app.js" defer></script>
</head>
<body>
<header class="bar">
<a class="brand" href="/"><img src="/static/icon.svg" alt="" width="28" height="28">orvane<span>{app}</span></a>
<nav>{links}</nav>
<div class="langs">{languages}</div>
<details class="who"><summary>{face}<span><small>{you}</small>{name}</span></summary>
<form method="post" action="/be"><p>{other}</p>{csrf}{choices}</form></details>
</header>
<main>{message}{body}</main>
<footer class="foot"><p>{footer}</p><a href="https://fastifo.com">fastifo.com</a></footer>
</body>
</html>""",
        lang=t.code, title=title, app=t("app"), links=links, languages=languages, face=face(ctx.me),
        you=t("nav.you"), name=ctx.me.name, other=t("nav.other"), csrf=csrf(ctx), choices=choices,
        message=tpl('<p class="message" role="status">{m}</p>', m=t(message)) if message else "",
        body=body, footer=t("footer"),
    )


def error(ctx: Context, status: int, text: str) -> Safe:
    t = ctx.t
    body = tpl('<section class="lead"><h1>{a}</h1><p>{b}</p><p><a class="button" href="/">{c}</a></p></section>',
               a=t("error.title", status=status), b=text, c=t("error.home"))
    return layout(ctx, t("error.title", status=status), body)


# ---------------------------------------------------------------- board


def board(ctx: Context) -> Safe:
    """One lane per person: whoever has requests to handle, the longest wait first."""
    t = ctx.t
    lanes: dict[int, list] = {}
    for request in purchases.open_requests(ctx.conn):
        person = purchases.holder(ctx.conn, request, ctx.people, ctx.today)
        lanes.setdefault(person.id, []).append(request)
    count = sum(len(requests) for requests in lanes.values())
    if not count:
        lead = t("board.empty")
    else:
        oldest = max(waited(ctx, request) for requests in lanes.values() for request in requests)
        lead = t("board.lead", open=t.count("n.request", count), oldest=t.count("n.day", oldest))
    mine_first = sorted(lanes.items(), key=lambda lane: (lane[0] != ctx.me.id, lane[1][0]["since"]))
    return layout(ctx, t("board.title"), tpl(
        '<section class="lead"><h1>{h}</h1><p>{p}</p><a class="button" href="/new">{i}{n}</a></section>'
        '<div class="lanes">{lanes}</div>',
        h=t("board.title"), p=lead, i=icon("plus"), n=t("nav.new"),
        lanes=[_lane(ctx, ctx.people[person_id], requests) for person_id, requests in mine_first],
    ), "nav.board")


def _lane(ctx: Context, person: rules.Person, requests: list) -> Safe:
    mine = person.id == ctx.me.id
    role = ctx.t("board.you") if mine else ctx.t("role." + person.role)
    return tpl(
        '<section class="lane{mine}"><header>{face}<div><h2>{name}</h2><p{c}>{role}</p></div></header>'
        '<ul>{slips}</ul></section>',
        mine=" mine" if mine else "", face=face(person), name=person.name, role=role,
        c=Safe(' class="yours"') if mine else "", slips=[_slip(ctx, request, person) for request in requests],
    )


def _slip(ctx: Context, request, person: rules.Person) -> Safe:
    t = ctx.t
    days = waited(ctx, request)
    stage = purchases.current_stage(ctx.conn, request)
    if stage is None:
        note = tpl('<span class="tag">{x}</span>', x=t("board.correct"))
    elif stage["person_id"] != person.id:
        note = tpl('<span class="tag">{x}</span>',
                   x=t("board.standin", name=ctx.people[stage["person_id"]].name))
    else:
        note = ""
    late = rules.is_late(date.fromisoformat(request["since"][:10]), ctx.today)
    return tpl(
        '<li><a class="slip" href="/requests/{id}"><span class="no">{no}</span><strong>{title}</strong>'
        '<span class="by">{who}, {dept}</span>{note}<span class="sum">{total}</span>'
        '<span class="wait{late}">{wait}</span>{dots}</a></li>',
        id=request["id"], no=f"{request['id']:04d}", title=request["title"],
        who=ctx.people[request["requester_id"]].name, dept=t("dept." + request["department"]),
        note=note, total=t.money(request["total"]), late=" late" if late else "",
        wait=t("since.days", days=t.count("n.day", days)) if days else t("since.today"),
        dots=_dots(ctx, request),
    )


def _dots(ctx: Context, request) -> Safe:
    stages = purchases.stages(ctx.conn, request)
    done = sum(stage["decision"] == "approved" for stage in stages)
    marks = ["on" if n < done else "now" if n == done else "" for n in range(len(stages))]
    label = ctx.t("stage.of", n=min(done + 1, len(stages)), total=len(stages))
    return tpl('<span class="dots" role="img" aria-label="{l}">{d}</span>', l=label,
               d=[tpl('<i class="{c}"></i>', c=mark) for mark in marks])


def waited(ctx: Context, request) -> int:
    return rules.working_days(date.fromisoformat(request["since"][:10]), ctx.today)


# ---------------------------------------------------------------- one request


def request_page(ctx: Context, request, typed: str = "", message: str = "") -> Safe:
    t = ctx.t
    title = t("request.number", n=f"{request['id']:04d}")
    return layout(ctx, title, tpl(
        '<div class="two"><article class="sheet">{sheet}</article><div class="side">{decision}'
        '<h2>{path}</h2><ol class="path">{stages}</ol><details class="history"><summary>{h}</summary>'
        '<ol>{history}</ol></details></div></div>',
        sheet=_sheet(ctx, request), decision=_decision(ctx, request, typed), path=t("request.path"),
        stages=_path(ctx, request), h=t("request.history"), history=_history(ctx, request),
    ), message=message)


def _sheet(ctx: Context, request) -> Safe:
    t = ctx.t
    facts = [
        (t("request.by"), f"{ctx.people[request['requester_id']].name}, {t('dept.' + request['department'])}"),
        (t("request.supplier"), request["supplier"]),
        (t("request.needed"), t.day(request["needed_by"])),
        (t("request.reason"), request["reason"]),
    ]
    if request["quote_name"]:
        link = tpl('<a href="/requests/{id}/quote">{i}{n}</a>', id=request["id"], i=icon("paper"),
                   n=request["quote_name"])
        facts.append((t("request.quote"), link))
    left = purchases.budget_left(ctx.conn, request["department"], ctx.now.year)
    if request["status"] in ("pending", "returned"):
        left -= request["total"]
    budget = t("request.budget", dept=t("dept." + request["department"]))
    return tpl(
        '<p class="no">{no}</p><h1>{title}</h1><p class="status is-{s}">{status}</p>'
        '<dl class="facts">{facts}</dl><table class="lines"><thead><tr><th>{a}</th><th class="n">{b}</th>'
        '<th class="n">{c}</th><th class="n">{d}</th></tr></thead><tbody>{rows}</tbody>'
        '<tfoot><tr><th colspan="3">{e}</th><td class="n">{total}</td></tr></tfoot></table>'
        '<p class="budget{over}"><span>{budget}</span><b>{left}</b></p>',
        no=f"{request['id']:04d}", title=request["title"], s=request["status"],
        status=t("status." + request["status"]),
        facts=[tpl("<div><dt>{k}</dt><dd>{v}</dd></div>", k=k, v=v) for k, v in facts],
        a=t("request.item"), b=t("request.quantity"), c=t("request.price"), d=t("request.amount"),
        rows=_rows(ctx, request), e=t("request.total"), total=t.money(request["total"]),
        budget=budget, left=t.money(left), over=" over" if left < 0 else "",
    )


def _rows(ctx: Context, request) -> list[Safe]:
    return [
        tpl('<tr><td>{l}</td><td class="n">{q}</td><td class="n">{p}</td><td class="n">{a}</td></tr>',
            l=line["label"], q=line["quantity"], p=ctx.t.money(line["unit_price"]),
            a=ctx.t.money(line["quantity"] * line["unit_price"]))
        for line in purchases.lines(ctx.conn, request["id"])
    ]


def _decision(ctx: Context, request, typed: str) -> Safe:
    """The box to decide, for the person it is waiting for; otherwise what they can still do."""
    t = ctx.t
    mine = request["requester_id"] == ctx.me.id
    if request["order_number"]:
        return tpl('<p class="actions"><a class="button" href="/orders/{n}">{l}</a></p>',
                   n=request["order_number"], l=t("request.open_order"))
    if mine and not request["closed_at"]:
        correct = tpl('<a class="button" href="/requests/{id}/correct">{l}</a>', id=request["id"],
                      l=t("request.correct")) if request["status"] == "returned" else ""
        return tpl('<div class="actions">{a}<form method="post" action="/requests/{id}/cancel">{c}'
                   '<button class="quiet">{l}</button></form></div>',
                   a=correct, id=request["id"], c=csrf(ctx), l=t("request.cancel"))
    stage = purchases.current_stage(ctx.conn, request)
    if stage is None or purchases.holder(ctx.conn, request, ctx.people, ctx.today).id != ctx.me.id:
        return Safe("")
    after = [s for s in purchases.stages(ctx.conn, request) if s["position"] > stage["position"]]
    then = t("decide.then", name=ctx.people[after[0]["person_id"]].name) if after else t("decide.last")
    return tpl(
        '<form class="decide" method="post" action="/requests/{id}/decide">{csrf}'
        '<input type="hidden" name="stage" value="{stage}"><h2>{title}</h2><p>{then}</p>'
        '<label for="comment">{comment} <small>{hint}</small></label>'
        '<textarea id="comment" name="comment" rows="3">{typed}</textarea>'
        '<div class="actions"><button class="button" name="decision" value="approve">{i}{yes}</button>'
        '<button class="plain" name="decision" value="return">{back}</button>'
        '<button class="plain red" name="decision" value="refuse">{no}</button></div></form>',
        id=request["id"], csrf=csrf(ctx), stage=stage["id"], title=t("decide.title"), then=then,
        comment=t("decide.comment"), hint=t("decide.hint"), typed=typed, i=icon("check"),
        yes=t("decide.approve"), back=t("decide.return"), no=t("decide.refuse"),
    )


def _path(ctx: Context, request) -> list[Safe]:
    t = ctx.t
    steps = [_step(ctx, "approved", ctx.people[request["requester_id"]].name, t("path.asked"),
                   t.moment(request["created_at"]))]
    current = purchases.current_stage(ctx.conn, request)
    for stage in purchases.stages(ctx.conn, request):
        name, level = ctx.people[stage["person_id"]].name, t("level." + stage["level"])
        if stage["decision"]:
            decided_by = ctx.people[stage["decided_by"]].name
            if decided_by != name:
                level = t("board.standin", name=name)
            steps.append(_step(ctx, stage["decision"], decided_by, level, t.moment(stage["decided_at"]),
                               stage["comment"]))
        elif current and stage["id"] == current["id"]:
            holder = purchases.holder(ctx.conn, request, ctx.people, ctx.today)
            if holder.name != name:
                name, level = holder.name, t("board.standin", name=name)
            days = waited(ctx, request)
            wait = t("since.days", days=t.count("n.day", days)) if days else t("since.today")
            steps.append(_step(ctx, "now", name, level, wait))
        else:
            steps.append(_step(ctx, "next", name, level, ""))
    done = request["order_number"]
    if done or not request["closed_at"]:
        steps.append(_step(ctx, "approved" if done else "next", t("path.order"), done or t("path.auto"), ""))
    return steps


def _step(ctx: Context, state: str, name: str, level: str, when: str, comment: str = "") -> Safe:
    mark = icon(MARKS[state]) if state in MARKS else icon("clock") if state == "now" else ""
    return tpl(
        '<li class="{s}"><span class="mark">{m}</span><div><strong>{n}</strong><span>{l}</span>{w}{c}</div></li>',
        s=state, m=mark, n=name, l=level, w=tpl("<time>{w}</time>", w=when) if when else "",
        c=tpl("<q>{c}</q>", c=comment) if comment else "",
    )


def _history(ctx: Context, request) -> list[Safe]:
    return [
        tpl("<li><time>{d}</time> {n} {a} {c}</li>", d=ctx.t.moment(line["at"]),
            n="" if line["action"] == "ordered" else ctx.people[line["person_id"]].name,
            a=ctx.t("action." + line["action"]), c=line["comment"])
        for line in purchases.history(ctx.conn, request["id"])
    ]


# ---------------------------------------------------------------- form


def form_page(ctx: Context, draft: purchases.Draft, request=None) -> Safe:
    t = ctx.t
    title = t("form.correct") if request else t("form.title")
    action = f"/requests/{request['id']}/correct" if request else "/new"

    def field(name: str, label: str, hint: str = "", kind: str = "text") -> Safe:
        problem = draft.errors.get(name)
        return tpl(
            '<div class="field"><label for="{n}">{l}</label>{h}'
            '<input id="{n}" name="{n}" type="{k}" value="{v}"{bad}>{e}</div>',
            n=name, l=t(label), h=tpl("<small>{x}</small>", x=t(hint)) if hint else "", k=kind,
            v=getattr(draft, name), bad=Safe(' aria-invalid="true"') if problem else "",
            e=_problem(ctx, problem),
        )

    lines = [(label, quantity, f"{price / 100:.2f}") for label, quantity, price in draft.lines]
    lines += [("", 1, "")] * max(1, 3 - len(lines))
    kept = tpl("<small>{x}</small>", x=t("form.quote_kept", name=request["quote_name"])) \
        if request and request["quote_name"] else ""
    return layout(ctx, title, tpl(
        '<form class="two" method="post" action="{action}" enctype="multipart/form-data" data-purchase>'
        '<div class="fields"><h1>{title}</h1>{check}{csrf}{name}<div class="pair">{supplier}{needed}</div>{reason}'
        '<fieldset><legend>{legend}</legend><div class="row head"><span>{a}</span><span>{b}</span><span>{c}</span>'
        '</div><div data-lines>{lines}</div>{line_error}'
        '<button type="button" class="quiet" data-add hidden>{plus}{add}</button></fieldset>'
        '<div class="field"><label for="quote">{quote}</label><small>{quote_hint}</small>{kept}'
        '<input id="quote" name="quote" type="file" accept=".pdf,.png,.jpg,.jpeg">{quote_error}</div>'
        '<button class="button">{send}</button></div>'
        '<aside class="side"><h2>{path_title}</h2><div data-path aria-live="polite">{path}</div></aside></form>',
        action=action, title=title, csrf=csrf(ctx),
        check=tpl('<p class="message" role="alert">{x}</p>', x=t("form.check")) if draft.errors else "",
        name=field("title", "form.name", "form.name_hint"), supplier=field("supplier", "request.supplier"),
        needed=field("needed_by", "request.needed", kind="date"),
        reason=field("reason", "request.reason", "form.reason_hint"), legend=t("form.lines"),
        a=t("request.item"), b=t("request.quantity"), c=t("request.price"),
        lines=[_line_inputs(ctx, *line) for line in lines],
        line_error=_problem(ctx, draft.errors.get("lines")), plus=icon("plus"), add=t("form.add"),
        quote=t("request.quote"), quote_hint=t("form.quote_hint", amount=t.money(rules.QUOTE_ABOVE)),
        kept=kept, quote_error=_problem(ctx, draft.errors.get("quote")), send=t("form.send"),
        path_title=t("form.path"), path=path_preview(ctx, draft.total),
    ), "" if request else "nav.new")


def _line_inputs(ctx: Context, label: str, quantity: int, price: str) -> Safe:
    t = ctx.t
    return tpl(
        '<div class="row"><input name="label" aria-label="{a}" value="{l}">'
        '<input name="quantity" aria-label="{b}" inputmode="numeric" value="{q}">'
        '<input name="price" aria-label="{c}" inputmode="decimal" value="{p}"></div>',
        a=t("request.item"), b=t("request.quantity"), c=t("request.price"), l=label, q=quantity, p=price,
    )


def _problem(ctx: Context, key: str | None) -> Safe:
    return tpl('<p class="problem">{x}</p>', x=ctx.t(key)) if key else Safe("")


def path_preview(ctx: Context, total: int) -> Safe:
    """Who will have to approve this amount. Also sent alone while the form is being filled."""
    t = ctx.t
    if total <= 0:
        return tpl('<p class="soft">{x}</p>', x=t("form.path_empty"))
    left = purchases.budget_left(ctx.conn, ctx.me.department, ctx.now.year)
    steps = []
    for stage in rules.approval_path(total, left, ctx.me, ctx.people):
        person = rules.who_decides(stage.person, ctx.me.id, ctx.people, ctx.today)
        level = t("level." + stage.level)
        if person.id != stage.person.id:
            level = t("board.standin", name=stage.person.name)
        steps.append(_step(ctx, "next", person.name, level, ""))
    steps.append(_step(ctx, "next", t("path.order"), t("path.auto"), ""))
    over = tpl('<p class="problem">{x}</p>', x=t("form.over")) if total > left else ""
    return tpl('<p class="big">{total}</p>{over}<ol class="path">{steps}</ol>',
               total=t.money(total), over=over, steps=steps)


# ---------------------------------------------------------------- decided requests and orders


def done_page(ctx: Context, requests: list, median: int | None) -> Safe:
    t = ctx.t
    rows = [
        tpl('<tr><td><a href="/requests/{id}">{title}</a><small>{who}, {dept}</small></td>'
            '<td class="n">{total}</td><td><span class="status is-{s}">{status}</span></td><td>{date}</td>'
            '<td>{order}</td></tr>',
            id=r["id"], title=r["title"], who=ctx.people[r["requester_id"]].name,
            dept=t("dept." + r["department"]), total=t.money(r["total"]), s=r["status"],
            status=t("status." + r["status"]), date=t.day(r["closed_at"]),
            order=tpl('<a href="/orders/{n}">{n}</a>', n=r["order_number"]) if r["order_number"] else "")
        for r in requests
    ]
    lead = "" if median is None else tpl("<p>{x}</p>", x=t("done.lead", days=t.count("n.day", median)))
    return layout(ctx, t("done.title"), tpl(
        '<section class="lead"><h1>{h}</h1>{lead}<a class="plain" href="/done.csv">{export}</a></section>'
        '<div class="scroll"><table class="list"><thead><tr><th>{a}</th><th class="n">{b}</th><th>{s}</th><th>{c}</th>'
        '<th>{d}</th></tr></thead><tbody>{rows}</tbody></table></div>',
        h=t("done.title"), lead=lead, export=t("done.export"), a=t("form.name"), b=t("request.amount"), s=t("done.answer"),
        c=t("done.date"), d=t("done.order"), rows=rows,
    ), "nav.done")


def order_page(ctx: Context, request) -> Safe:
    t = ctx.t
    names = ", ".join(ctx.people[s["decided_by"]].name for s in purchases.stages(ctx.conn, request)
                      if s["decision"] == "approved")
    facts = [(t("order.to"), request["supplier"]), (t("order.date"), t.day(request["closed_at"])),
             (t("order.deliver"), t.day(request["needed_by"])), (t("order.approved"), names)]
    return layout(ctx, request["order_number"], tpl(
        '<p class="actions no-print"><button class="button" type="button" data-print hidden>{p}</button>'
        '<a class="plain" href="/requests/{id}">{b}</a></p>'
        '<article class="sheet order"><p class="company">orvane</p><h1>{t} {n}</h1><dl class="facts">{facts}</dl>'
        '<table class="lines"><thead><tr><th>{a}</th><th class="n">{q}</th><th class="n">{u}</th>'
        '<th class="n">{m}</th></tr></thead><tbody>{rows}</tbody><tfoot><tr><th colspan="3">{e}</th>'
        '<td class="n">{total}</td></tr></tfoot></table><p>{note}</p></article>',
        p=t("order.print"), id=request["id"], b=t("order.back"), t=t("order.title"), n=request["order_number"],
        facts=[tpl("<div><dt>{k}</dt><dd>{v}</dd></div>", k=k, v=v) for k, v in facts],
        a=t("request.item"), q=t("request.quantity"), u=t("request.price"), m=t("request.amount"),
        rows=_rows(ctx, request), e=t("request.total"), total=t.money(request["total"]),
        note=t("order.quote_number"),
    ))
