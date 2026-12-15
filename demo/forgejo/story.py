"""The made-up content of the Forgejo demo, played out by seed.py.

A fictional lab, "Example Lab", keeps its documents in a plain git repository
(LEGACY_COMMITS, backdated). They are imported into a versioned-md repository
in one PR, and then changed through reviewed PRs on Forgejo (CHANGES).
"""

# Forgejo users, also added to people.json: (handle, name, initials).
# All log in with the password "demo-password".
PEOPLE = [
    ("ada", "Ada Lovelace", "AL"),
    ("grace", "Grace Hopper", "GH"),
    ("alan", "Alan Turing", "AT"),
    ("katherine", "Katherine Johnson", "KJ"),
]

# The lab's old documents repository: (date, author name, message, files).
# Each commit appends its text to the files (creating them on first use).
# Authors are given by name, so the import has to match them to handles.
LEGACY_COMMITS = [
    (
        "2025-02-03T10:15:00",
        "Ada Lovelace",
        "Add onboarding and sample intake",
        {
            "onboarding.md": (
                "# Onboarding new lab members\n\n"
                "Welcome to Example Lab. This page lists what to do in your first week.\n\n"
                "## First day\n\n"
                "- Collect your key card from the front desk.\n"
                "- Read the lab safety rules and sign the safety form.\n"
            ),
            "sample-intake.md": (
                "# Sample intake\n\n"
                "Every sample that arrives in the lab is registered before it is stored.\n\n"
                "## Registering a sample\n\n"
                "1. Check the sample against the delivery note.\n"
                "2. Give it the next free sample ID from the intake sheet.\n"
                "3. Write the ID on the tube with a freezer-proof marker.\n"
            ),
        },
    ),
    (
        "2025-03-17T14:02:00",
        "Grace Hopper",
        "Add instrument pages",
        {
            "instruments/plate-reader.md": (
                "# Plate reader\n\n"
                "The plate reader is in room B214. Book it in the shared calendar.\n\n"
                "## Starting a run\n\n"
                "1. Switch on the reader and wait for the lamp to warm up (10 minutes).\n"
                "2. Open the control software and choose a protocol.\n"
            ),
            "instruments/centrifuge.md": (
                "# Centrifuge\n\n"
                "The large centrifuge takes up to six 50 ml tubes.\n\n"
                "## Balancing\n\n"
                "Always balance the rotor: opposite tubes must weigh the same within 0.1 g.\n"
            ),
        },
    ),
    (
        "2025-05-08T09:30:00",
        "Katherine Johnson",
        "Add freezer inventory and data backups",
        {
            "freezer-inventory.md": (
                "# Freezer inventory\n\n"
                "The lab has two -80 °C freezers, F1 and F2. Each rack has a sheet in the inventory.\n\n"
                "## Adding samples\n\n"
                "Record the sample ID, box and position before you close the freezer.\n"
            ),
            "data/backups.md": (
                "# Data backups\n\n"
                "Instrument data is copied to the lab server every night.\n\n"
                "## What is backed up\n\n"
                "- Everything under `/data/instruments` on the lab server.\n"
            ),
        },
    ),
    (
        "2025-09-22T16:45:00",
        "Alan Turing",
        "Centrifuge: cleaning after spills",
        {
            "instruments/centrifuge.md": (
                "\n## Spills\n\n"
                "Stop the run, wait five minutes before opening the lid, and wipe the rotor with 70 % ethanol.\n"
            ),
        },
    ),
    (
        "2026-01-12T11:20:00",
        "Ada Lovelace",
        "Onboarding: accounts",
        {
            "onboarding.md": ("\n## Accounts\n\nAsk Katherine for an account on the lab server and on Forgejo.\n"),
        },
    ),
]

# Changes made through PRs after the import, in order. Each opens a PR as
# "author", gets an approving review from each of "approvers" (and a plain
# comment from each of "commenters", which does not count as a review),
# and is merged. "edits" append text to documents under docs/reference/lab/;
# "new" creates a document with `versioned-md doc create` first.
CHANGES = [
    {
        "title": "Freezer inventory: add the alarm procedure",
        "author": "ada",
        "approvers": ["grace"],
        "edits": {
            "freezer-inventory.md": (
                "\n## When the alarm sounds\n\n"
                "1. Check the display: the alarm goes off above -70 °C.\n"
                "2. Move the racks to the other freezer if it does not recover within 30 minutes.\n"
                "3. Tell Ada or Katherine.\n"
            ),
        },
    },
    {
        "title": "Plate reader: new control software",
        "author": "katherine",
        "approvers": ["alan"],
        "edits": {
            "instruments/plate-reader.md": (
                "\n## Control software\n\n"
                "Since version 4 of the control software, protocols are saved per user. "
                "Log in with your lab account to see your own.\n"
            ),
        },
    },
    {
        "title": "Sample intake: clarify labelling",
        "author": "grace",
        "approvers": ["ada", "katherine"],
        "edits": {
            "sample-intake.md": (
                "\n## Labels\n\n"
                "Use the printed labels from the intake sheet where possible. "
                "Handwritten labels must include the sample ID and the date.\n"
            ),
        },
    },
    {
        "title": "Add a page on waste disposal",
        "author": "alan",
        "approvers": ["grace"],
        "new": ("waste-disposal.md", "Waste disposal", "How to dispose of lab waste."),
        "edits": {
            "waste-disposal.md": (
                "\n## Biological waste\n\n"
                "Autoclave biological waste before it leaves the lab.\n\n"
                "## Sharps\n\n"
                "Put needles and blades in the yellow sharps container. Never recap needles.\n"
            ),
        },
    },
    {
        "title": "Onboarding and backups after the move to building C",
        "author": "ada",
        "approvers": ["katherine"],
        "commenters": ["alan"],
        "edits": {
            "onboarding.md": (
                "\n## Building C\n\n"
                "Since the move, the lab is on the second floor of building C. "
                "Your key card works for both doors.\n"
            ),
            "data/backups.md": (
                "\n## Off-site copy\n\nSince the move to building C, a weekly copy is also kept off site.\n"
            ),
        },
    },
    {
        "title": "Plate reader: troubleshooting",
        "author": "alan",
        "approvers": ["katherine"],
        "edits": {
            "instruments/plate-reader.md": (
                "\n## Troubleshooting\n\n"
                "If the reader reports a lamp error, switch it off for a minute and start again. "
                "If the error comes back, put a note on the reader and tell Grace.\n"
            ),
        },
    },
    {
        "title": "Freezer inventory: quarterly check",
        "author": "katherine",
        "approvers": ["ada"],
        "edits": {
            "freezer-inventory.md": (
                "\n## Quarterly check\n\n"
                "Every quarter, compare each rack with its sheet and remove samples that are no longer needed.\n"
            ),
        },
    },
]
