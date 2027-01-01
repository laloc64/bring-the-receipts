"""Invented companies and what they sell. None of them is real."""

COMPANIES = [
    "Marrowby Kitchens Ltd",
    "Tindlewick Studios Ltd",
    "Oakhollow Outfitters Ltd",
    "Pepperglen Hotels Ltd",
    "Brasswhistle Events Ltd",
    "Fernquay Interiors Ltd",
]

# What is sold, and its lowest and highest unit price in cents.
CATALOGS = {
    "paper": [
        ("A4 paper, box of 5 reams", 1890, 3450),
        ("Kraft envelopes, pack of 500", 2240, 4180),
        ("Archive boxes, pack of 20", 2975, 5260),
        ("Notebooks, pack of 12", 1645, 3890),
    ],
    "cleaning": [
        ("Office cleaning, per visit", 7350, 14900),
        ("Window cleaning", 11800, 26400),
        ("Carpet deep clean, per room", 8450, 17300),
        ("Cleaning supplies, restock", 4320, 9870),
    ],
    "software": [
        ("Team licence, per seat", 1290, 4900),
        ("Cloud backup, monthly", 5900, 18900),
        ("Remote support, per hour", 6800, 12400),
        ("Setup of new user", 2450, 5600),
    ],
    "catering": [
        ("Lunch buffet, per person", 1175, 2890),
        ("Coffee service, per day", 5480, 12350),
        ("Fruit basket, large", 2360, 4790),
        ("Sandwich platter", 3180, 6240),
    ],
    "courier": [
        ("Same-day delivery", 1840, 5230),
        ("Pallet transport", 9650, 23800),
        ("Next-day parcel", 875, 2460),
        ("Storage, per week", 6240, 15700),
    ],
    "hardware": [
        ("Cordless drill", 6890, 15900),
        ("Shelf brackets, box of 50", 2780, 6340),
        ("Safety gloves, pack of 24", 1935, 4870),
        ("Work lamp", 3460, 8120),
    ],
    "printing": [
        ("Flyers, 1,000 copies", 8640, 19500),
        ("Business cards, box of 250", 1980, 4350),
        ("Roll-up banner", 7420, 16800),
        ("Bound catalogue", 640, 1870),
    ],
    "furniture": [
        ("Office chair", 9870, 28400),
        ("Folding table", 6530, 14700),
        ("Desk lamp", 2370, 6980),
        ("Filing cabinet", 11600, 27900),
    ],
    "maintenance": [
        ("Boiler inspection", 9400, 21500),
        ("Plumbing repair, per hour", 5650, 9800),
        ("Electrical check", 8750, 18600),
        ("Air filter replacement", 3140, 7690),
    ],
}

SUPPLIERS = [
    ("Quillfeather Paper", "paper"),
    ("Dunmarrow Stationers", "paper"),
    ("Papyrella Supplies", "paper"),
    ("Brightmoss Cleaning", "cleaning"),
    ("Sudsworth Services", "cleaning"),
    ("Glimmerdale Hygiene", "cleaning"),
    ("Cobaltree Software", "software"),
    ("Nimblefox Systems", "software"),
    ("Hexaloom Digital", "software"),
    ("Saffronbury Catering", "catering"),
    ("Crumbleford Foods", "catering"),
    ("Juniperhill Kitchen", "catering"),
    ("Swiftheron Couriers", "courier"),
    ("Wagonmere Freight", "courier"),
    ("Parcelwick Express", "courier"),
    ("Ironthistle Hardware", "hardware"),
    ("Boltonbrook Tools", "hardware"),
    ("Hammersedge Trade", "hardware"),
    ("Inkwhistle Printing", "printing"),
    ("Presslington Graphics", "printing"),
    ("Vellumgate Press", "printing"),
    ("Oakenfjord Furniture", "furniture"),
    ("Chairwright Contract", "furniture"),
    ("Larchmantle Interiors", "furniture"),
    ("Copperglen Maintenance", "maintenance"),
    ("Valvestone Plumbing", "maintenance"),
    ("Amperidge Electric", "maintenance"),
    ("Fixwell Harrow Repairs", "maintenance"),
]

# They are paid without any invoice, and nobody approved them.
STRANGERS = [
    "Greycastle Advisory",
    "Molehurst Consulting",
    "Zephyrline Media",
    "Tarnbeck Holdings",
    "Umberlock Partners",
    "Silvergrove Trading",
]
