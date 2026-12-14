"""Demo ERP feed (labelled demo data, not a real ERP). It exercises every preview outcome: links to existing demo
accounts, one new learner, a teaching assignment, and three conflicts a person must resolve."""
OFFERING = "26BB1314E-2026-A"

FEED = {
    "people": [
        {"id": "DEMO-S-0001", "name": "Asha (demo learner)", "email": "learner1@demo.example.org", "kind": "learner"},
        {"id": "DEMO-S-0002", "name": "Ravi (demo learner)", "email": "learner2@demo.example.org", "kind": "learner"},
        {"id": "DEMO-S-0003", "name": "Kiran (demo learner)", "email": "learner3@demo.example.org", "kind": "learner"},
        {"id": "DEMO-S-0004", "name": "Meena (demo learner)", "email": "learner3@demo.example.org", "kind": "learner"},
        {"id": "DEMO-S-0005", "name": "Unnamed record", "email": "not-an-email", "kind": "learner"},
        {"id": "DEMO-F-0001", "name": "Demo Faculty", "email": "faculty@demo.example.org", "kind": "faculty"},
    ],
    "enrolments": [
        {"person": "DEMO-S-0001", "offering": OFFERING},
        {"person": "DEMO-S-0002", "offering": OFFERING},
        {"person": "DEMO-S-0003", "offering": OFFERING},
        {"person": "DEMO-S-0003", "offering": "NO-SUCH-OFFERING-2026-B"},
    ],
    "teaching": [{"person": "DEMO-F-0001", "offering": OFFERING}],
}
