"""An invented company to try the application with. Dates are counted back from today."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import purchases
import rules
from purchases import Draft

PEOPLE = [
    (1, "Salma Idrissi", "employee", "Workshop", None),
    (2, "Driss Amrani", "manager", "Workshop", None),
    (3, "Claire Fontaine", "manager", "Shop", None),
    (4, "Omar Belkadi", "finance", "Office", None),
    (5, "Hind Tazi", "director", "Office", None),
    (6, "Lucas Meyer", "employee", "Shop", None),
    (7, "Nora Bennis", "buyer", "Office", None),
    (8, "Yassine Alaoui", "employee", "Delivery", None),
    (9, "Marta Silva", "manager", "Delivery", 2),  # away: Driss stands in
]
BUDGETS = {"Workshop": 60_000_00, "Shop": 18_000_00, "Delivery": 9_000_00, "Office": 12_000_00}

# Every text is an (English, French) pair. A request is: title, supplier, reason,
# lines (item, quantity, price in cents), requester, working days since it was asked,
# then what each approver did (days later, decision, comment).
REQUESTS = [
    (("Spray booth filters", "Filtres de cabine de peinture"), "Filtavel",
     ("Filters are changed twice a year.", "Les filtres se changent deux fois par an."),
     [(("Paint stop filter, roll of 20 m", "Filtre retient-peinture, rouleau de 20 m"), 3, 118_00)],
     1, 34, [(1, "approve", None)]),
    (("Photo shoot, spring range", "Photos de la collection de printemps"), "Studio Lumen",
     ("The catalogue goes to print in January.", "Le catalogue part à l'impression en janvier."),
     [(("Half day in the studio", "Demi-journée en studio"), 2, 780_00),
      (("Retouched pictures", "Photos retouchées"), 40, 14_50)],
     6, 30, [(1, "approve", None),
             (3, "approve", ("Within the marketing budget.", "Dans le budget de communication."))]),
    (("Second coffee machine", "Deuxième machine à café"), "Cafévalo",
     ("The queue is long at ten o'clock.", "On fait la queue à dix heures."),
     [(("Bean to cup machine", "Machine à grains"), 1, 1_490_00)],
     6, 26, [(2, "refuse", ("Not this year: let us repair the first one.",
                            "Pas cette année : réparons d'abord la première."))]),
    (("CNC router spindle", "Broche de la fraiseuse"), "Holzmek",
     ("The current spindle vibrates and marks the wood.", "La broche actuelle vibre et marque le bois."),
     [(("Spindle 9 kW", "Broche 9 kW"), 1, 4_860_00), (("Fitting on site", "Pose sur place"), 1, 640_00)],
     1, 22, [(1, "approve", None), (2, "approve", None),
             (5, "approve", ("Agreed. Ask for a two year warranty.", "D'accord. Demandez deux ans de garantie."))]),
    (("Lifting straps", "Sangles de levage"), "Sanglex",
     ("Three straps failed the yearly check.", "Trois sangles ont été refusées au contrôle annuel."),
     [(("Strap 3 t, 4 m", "Sangle 3 t, 4 m"), 6, 24_20)], 8, 15, [(1, "approve", None)]),
    (("Oak boards, January batch", "Planches de chêne, lot de janvier"), "Scierie Chenevral",
     ("Tables ordered for the hotel in Lisbon.", "Tables commandées pour l'hôtel de Lisbonne."),
     [(("Oak board 27 mm, m³", "Planche de chêne 27 mm, m³"), 6, 1_290_00), (("Transport", "Transport"), 1, 310_00)],
     1, 8, [(1, "approve", None),
            (3, "approve", ("Price checked against last year.", "Prix comparé à celui de l'an dernier."))]),
    (("Repair of the van tail lift", "Réparation du hayon du camion"), "Hydro Services",
     ("It stops halfway when the van is loaded.", "Il s'arrête à mi-course quand le camion est chargé."),
     [(("Hydraulic cylinder", "Vérin hydraulique"), 1, 1_240_00),
      (("Labour, hours", "Main-d'œuvre, heures"), 11, 72_00)], 8, 7, []),
    (("Two tablets for the counters", "Deux tablettes pour les comptoirs"), "Digitorel",
     ("Customers ask to see the fabrics on screen.", "Les clients demandent à voir les tissus à l'écran."),
     [(("Tablet 11 inch", "Tablette 11 pouces"), 2, 349_00)],
     6, 6, [(1, "return", ("Which model exactly? Please attach the quote.",
                           "Quel modèle exactement ? Joignez le devis."))]),
    (("Dust extraction, yearly service", "Aspiration, entretien annuel"), "Ventarel",
     ("Compulsory before the inspection.", "Obligatoire avant le contrôle."),
     [(("Service of 4 units", "Entretien de 4 appareils"), 1, 1_180_00)], 1, 5, [(1, "approve", None)]),
    (("Window display lighting", "Éclairage de la vitrine"), "Lumadeco",
     ("Half of the spotlights no longer work.", "La moitié des spots ne marche plus."),
     [(("LED spotlight on rail", "Spot LED sur rail"), 12, 58_00), (("Rail 2 m", "Rail 2 m"), 4, 31_00)],
     6, 4, [(2, "approve", None)]),
    (("Band saw blades", "Lames de scie à ruban"), "Lamorane",
     ("One blade left in stock.", "Il reste une lame en stock."),
     [(("Blade 4400 x 27 mm", "Lame 4400 x 27 mm"), 12, 26_00)], 1, 2, []),
    (("Wood glue, 60 kg", "Colle à bois, 60 kg"), "Colles du Rif",
     ("Two weeks of stock left.", "Il reste deux semaines de stock."),
     [(("D3 glue, 10 kg bucket", "Colle D3, seau de 10 kg"), 6, 71_00)], 1, 1, []),
    (("Winter tyres, two vans", "Pneus d'hiver, deux camions"), "Pneus Express",
     ("Mountain deliveries start again in January.", "Les livraisons en montagne reprennent en janvier."),
     [(("Tyre 235/65 R16", "Pneu 235/65 R16"), 8, 95_00)], 8, 0, []),
]


def fill(conn, today: date, language: str = "en") -> None:
    """Write the people, the budgets and a few weeks of requests, using the real operations."""
    def say(pair) -> str:
        return pair[language == "fr"] if pair else ""

    back_on = (today + timedelta(days=9)).isoformat()
    conn.executemany(
        "INSERT INTO people (id, name, role, department, away_until, delegate_id) VALUES (?, ?, ?, ?, ?, ?)",
        [(*person[:4], back_on if person[4] else None, person[4]) for person in PEOPLE],
    )
    conn.executemany(
        "INSERT INTO budgets (department, year, amount) VALUES (?, ?, ?)",
        [(name, year, amount) for name, amount in BUDGETS.items() for year in (today.year - 1, today.year)],
    )
    everyone = purchases.people(conn)
    needed = (today + timedelta(days=21)).isoformat()
    for title, supplier, reason, lines, requester_id, asked, decisions in REQUESTS:
        start = _workday(today, asked)
        draft = Draft(say(title), supplier, say(reason), needed, [(say(x), n, price) for x, n, price in lines])
        if draft.total > rules.QUOTE_ABOVE and supplier != "Digitorel":  # one quote is missing, on purpose
            words = ("Quote", "Total") if language == "en" else ("Devis", "Total")
            text = [f"{words[0]} - {supplier}", say(title), f"{words[1]}: {draft.total / 100:.2f} EUR"]
            draft.quote = (words[0].lower() + ".pdf", sample_pdf(text))
        request_id = purchases.create(conn, everyone[requester_id], draft, _at(start, 9))
        for later, decision, comment in decisions:
            request = purchases.get(conn, request_id)
            day = min(_next_workday(start + timedelta(days=later)), today)
            person = purchases.holder(conn, request, everyone, day)
            stage = purchases.current_stage(conn, request)
            purchases.decide(conn, request_id, stage["id"], person, decision, say(comment), _at(day, 11))


def sample_pdf(lines: list[str]) -> bytes:
    """A real one-page PDF, so that the attachments of the demonstration can be opened."""
    text = " T* ".join("(%s) Tj" % line.translate({40: None, 41: None, 92: None}) for line in lines)
    page = f"BT /F1 18 Tf 24 TL 60 760 Td {text} ET".encode("cp1252", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(page), page),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    file, places = b"%PDF-1.4\n", []
    for number, content in enumerate(objects, 1):
        places.append(len(file))
        file += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    return file + (
        b"xref\n0 6\n0000000000 65535 f \n%strailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (table, len(file))
    )


def _workday(today: date, working_days_ago: int) -> date:
    day = today
    while day.weekday() > 4 or rules.working_days(day, today) < working_days_ago:
        day -= timedelta(days=1)
    return day


def _next_workday(day: date) -> date:
    while day.weekday() > 4:
        day += timedelta(days=1)
    return day


def _at(day: date, hour: int) -> datetime:
    return datetime.combine(day, time(hour, (day.day * 7) % 60))
