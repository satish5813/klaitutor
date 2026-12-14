"""Curated DEMO slides, alternatives and misconceptions for the SQL and KPI slices."""
from app.content.demo_lessons import SQL_SETUP

SLIDES = {
    "W3.1": [
        {"title": "SQL joins: what you will be able to do", "layoutId": "objectives",
         "blocks": ["Choose INNER or LEFT JOIN for a business question", "Predict the number of result rows", "Avoid double-counted totals"]},
        {"title": "Two tables, one key", "layoutId": "table",
         "table": [["customers.id", "name"], ["1", "A"], ["2", "B"]],
         "table2": [["orders.id", "customer_id", "amount"], ["101", "1", "500"], ["102", "1", "300"]],
         "blocks": ["orders.customer_id points at customers.id"]},
        {"title": "INNER vs LEFT", "layoutId": "comparison",
         "left": ["INNER JOIN", "Only matching rows", "B disappears"], "right": ["LEFT JOIN", "Every customer", "B kept with NULL"]},
        {"title": "INNER JOIN result", "layoutId": "annotated_code",
         "code": "select c.name, o.id\nfrom customers c\njoin orders o on o.customer_id = c.id;", "blocks": ["2 rows: A-101, A-102"]},
        {"title": "LEFT JOIN result", "layoutId": "annotated_code",
         "code": "select c.name, o.id\nfrom customers c\nleft join orders o on o.customer_id = c.id;", "blocks": ["3 rows: A-101, A-102, B-NULL"]},
        {"title": "Counting real orders", "layoutId": "worked_calculation",
         "steps": ["COUNT(*) counts the NULL row → B shows 1", "COUNT(o.id) skips NULL → B shows 0", "A has 2 orders; total amount 800"]},
        {"title": "Fan-out: the silent double count", "layoutId": "worked_calculation",
         "steps": ["Join customer (credit limit 1000) to 2 orders", "SUM(credit_limit) = 2000 — wrong", "Aggregate orders first, then join"]},
        {"title": "Your turn", "layoutId": "practice", "blocks": ["Students and submissions: list every student with their submission count"],
         "checkId": "Q-W3.1-transfer"},
        {"title": "Recap", "layoutId": "recap", "blocks": ["INNER keeps matches", "LEFT keeps every left row", "Count a right-table column",
                                                             "Watch the grain before summing"]},
        {"title": "References", "layoutId": "references", "blocks": ["Course handout, Week 3 (page to be confirmed against the SLM)",
                                                                     "Proposed knowledge map: F3 → F4 → W3.1"]},
    ],
    "W7.2": [
        {"title": "Funnels: what you will be able to do", "layoutId": "objectives",
         "blocks": ["Compute stage conversion with the right denominator", "Find the weakest stage"]},
        {"title": "The funnel (illustrative numbers)", "layoutId": "table",
         "table": [["Stage", "People"], ["Visitors", "2000"], ["Sign-ups", "400"], ["Trials", "120"], ["Paid", "30"]]},
        {"title": "Stage rates", "layoutId": "worked_calculation",
         "steps": ["Sign-up 400 ÷ 2000 = 20%", "Trial 120 ÷ 400 = 30%", "Paid 30 ÷ 120 = 25%", "Overall 30 ÷ 2000 = 1.5%"]},
        {"title": "The denominator trap", "layoutId": "comparison",
         "left": ["Wrong", "30 ÷ 400 = 7.5%", "Mixes two stages"], "right": ["Right", "30 ÷ 120 = 25%", "Paid vs trial"]},
        {"title": "Your turn", "layoutId": "practice", "blocks": ["Admissions funnel: find the weakest stage"], "checkId": "Q-W7.2-transfer"},
        {"title": "Recap", "layoutId": "recap", "blocks": ["Stage rate = this ÷ previous", "Overall = last ÷ first", "Fix the weakest stage first"]},
    ],
}
# Telugu first draft (needs local-language review). Code and table values stay in English/ASCII.
SLIDES_TE = {
    "W3.1": [
        {"title": "SQL జాయిన్లు: మీరు ఏమి నేర్చుకుంటారు", "layoutId": "objectives",
         "blocks": ["వ్యాపార ప్రశ్నకు INNER లేదా LEFT JOIN ఎంచుకోవడం", "ఫలితంలో ఎన్ని వరుసలు వస్తాయో ముందే అంచనా వేయడం",
                    "మొత్తాలు రెండుసార్లు లెక్కించబడకుండా చూడడం"]},
        {"title": "INNER మరియు LEFT తేడా", "layoutId": "comparison",
         "left": ["INNER JOIN", "సరిపోలిన వరుసలు మాత్రమే", "B కనిపించదు"], "right": ["LEFT JOIN", "ప్రతి కస్టమర్ ఉంటారు", "B కు NULL వస్తుంది"]},
        {"title": "సారాంశం", "layoutId": "recap", "blocks": ["INNER సరిపోలినవి మాత్రమే ఉంచుతుంది", "LEFT ఎడమ పట్టికలోని ప్రతి వరుసను ఉంచుతుంది",
                                                           "COUNT(o.id) నిజమైన ఆర్డర్లను మాత్రమే లెక్కిస్తుంది"]},
    ],
}

for deck in [*SLIDES.values(), *SLIDES_TE.values()]:
    for s in deck:
        parts = s.get("blocks") or s.get("steps") or [*s.get("left", []), *s.get("right", [])] or [", ".join(r) for r in s.get("table", [])]
        s.setdefault("speakerNotes", ". ".join(parts))
        s.setdefault("altText", s["title"])
        s.setdefault("citationIds", ["proposed-mapping"])
        s.setdefault("checkId", None)

MISCONCEPTIONS = [
    {"id": "M-JOIN-INNER-DROP", "node": "W3.1", "text": "Uses INNER JOIN and loses customers without orders",
     "signature": {"numeric": 2}, "methods": ["row_simulation", "trace"]},
    {"id": "M-JOIN-FANOUT", "node": "W3.1", "text": "Sums a customer-level value after a one-to-many join (fan-out double count)",
     "signature": {"numeric": 4}, "methods": ["row_simulation", "whiteboard"]},
    {"id": "M-JOIN-COUNTSTAR", "node": "W3.1", "text": "Uses COUNT(*) after LEFT JOIN and counts the NULL row",
     "signature": {"numeric": 1}, "methods": ["trace", "row_simulation"]},
    {"id": "M-FK-DIRECTION", "node": "F4", "text": "Places the foreign key on the 'one' side", "methods": ["flashcards", "case"]},
    {"id": "M-PK-NAME", "node": "F3", "text": "Treats a name as a unique identifier", "methods": ["flashcards"]},
    {"id": "M-DENOM", "node": "W7.2", "text": "Divides by the wrong stage (or the top of the funnel) for a stage rate",
     "signature": {"numeric": 7.5}, "methods": ["count_table", "case"]},
    {"id": "M-RATE-RAW", "node": "F7", "text": "Compares raw counts instead of rates", "methods": ["count_table", "flashcards"]},
]

ALTERNATIVES = [
    {"node": "W3.1", "method": "row_simulation", "title": "Match the rows yourself", "duration_min": 6, "misconceptions": ["M-JOIN-INNER-DROP", "M-JOIN-FANOUT", "M-JOIN-COUNTSTAR"],
     "data": {"left": {"name": "customers", "cols": ["id", "name"], "rows": [[1, "A"], [2, "B"]]},
              "right": {"name": "orders", "cols": ["id", "customer_id", "amount"], "rows": [[101, 1, 500], [102, 1, 300]]},
              "key": ["id", "customer_id"], "join": "left", "expected_rows": 3, "expected_real_orders": 2},
     "steps": ["For each customer, tap Match, then tap every order whose customer_id matches", "Mark customers with no order as a NULL row (No match)",
               "Count the joined rows, then count real orders"],
     "check": {"setup": SQL_SETUP, "query": "select count(*) from customers c left join orders o on o.customer_id=c.id", "expect": 3}},
    {"node": "W3.1", "method": "trace", "title": "Watch a LEFT JOIN step by step", "duration_min": 4,
     "frames": [{"cursor": "A", "emit": ["A-101", "A-102"]}, {"cursor": "B", "emit": ["B-NULL"]}, {"cursor": "end", "emit": []}]},
    {"node": "W3.1", "method": "flashcards", "title": "Join vocabulary", "duration_min": 5,
     "cards": [{"front": "INNER JOIN keeps…", "back": "only rows that match in both tables"},
               {"front": "LEFT JOIN keeps…", "back": "every row of the left table; unmatched right columns are NULL"},
               {"front": "COUNT(o.id) vs COUNT(*)", "back": "COUNT(column) skips NULL; COUNT(*) counts every row"},
               {"front": "Fan-out", "back": "one left row repeated per matching right row"},
               {"front": "Anti-join", "back": "LEFT JOIN … WHERE right.key IS NULL"}]},
    {"node": "W3.1", "method": "mindmap", "title": "Join map", "duration_min": 3,
     "center": "JOIN", "branches": [{"label": "INNER", "children": ["matches only"]}, {"label": "LEFT", "children": ["all left rows", "NULL fill"]},
                                    {"label": "Pitfalls", "children": ["COUNT(*)", "fan-out", "WHERE on right table"]}]},
    {"node": "W3.1", "method": "whiteboard", "title": "Whiteboard: fixing fan-out", "duration_min": 5,
     "steps": ["Write customers with credit_limit", "Join to orders: credit limit repeats", "Sum is doubled", "Aggregate orders first", "Join the totals"]},
    {"node": "W3.1", "method": "story", "title": "The missing welcome-back list", "duration_min": 4,
     "text": "Priya ran an INNER JOIN to find customers to email. Customer B, who never ordered, was exactly who marketing wanted — and "
             "B was missing. Switching to LEFT JOIN with WHERE o.id IS NULL found B."},
    {"node": "W3.1", "method": "roleplay", "title": "Explain it to the marketing head", "duration_min": 5,
     "prompt": "You are the analyst. In three sentences, explain why the first list missed customer B and how you fixed it."},
    {"node": "W3.1", "method": "case", "title": "Revenue does not reconcile", "duration_min": 8,
     "text": "The dashboard shows revenue 2× the finance ledger after a new join to a promotions table.",
     "questions": ["What grain is each table?", "Where does fan-out occur?", "Write the corrected query."]},
    {"node": "W3.1", "method": "application_sim", "title": "Build the retention list", "duration_min": 7,
     "task": "Write a query returning customers without orders.", "check": {"setup": SQL_SETUP,
                                                                              "query": "select c.name from customers c left join orders o on o.customer_id=c.id where o.id is null",
                                                                              "expect_rows": [["B"]]}},
    {"node": "W3.1", "method": "printable", "title": "One-page join notes", "duration_min": 3, "sections": ["INNER vs LEFT", "Counting", "Fan-out"]},
    {"node": "W7.2", "method": "count_table", "title": "Fill the denominator table", "duration_min": 6, "misconceptions": ["M-DENOM"],
     "rows": [{"stage": "Sign-up", "numerator": 400, "denominator": 2000}, {"stage": "Trial", "numerator": 120, "denominator": 400},
              {"stage": "Paid", "numerator": 30, "denominator": 120}],
     "steps": ["Pick the denominator for each stage", "Compute the rate", "Mark the weakest stage"]},
    {"node": "W7.2", "method": "flashcards", "title": "Funnel words", "duration_min": 4,
     "cards": [{"front": "Stage conversion", "back": "this stage ÷ previous stage"}, {"front": "Overall conversion", "back": "last stage ÷ first stage"},
               {"front": "Weakest stage", "back": "the lowest stage conversion"}]},
    {"node": "W7.2", "method": "case", "title": "Admissions funnel", "duration_min": 8,
     "text": "Enquiries 1500 → applications 450 → offers 180 → enrolments 90 (illustrative).",
     "questions": ["Compute each stage rate", "Which stage would you fix first, and why?"]},
    {"node": "W7.2", "method": "story", "title": "The 7.5% that wasn't", "duration_min": 3,
     "text": "A manager reported paid conversion as 7.5% by dividing paid users by sign-ups. The trial-to-paid stage was actually 25%; "
             "the real leak was sign-up to trial."},
    {"node": "F4", "method": "flashcards", "title": "Keys", "duration_min": 3,
     "cards": [{"front": "Foreign key lives on…", "back": "the many side (child table)"}, {"front": "orders.customer_id stores…", "back": "customers.id"}]},
    {"node": "F4", "method": "case", "title": "Design invoice tables", "duration_min": 6,
     "text": "An invoice has many lines.", "questions": ["Which table has the foreign key?", "What does it reference?"]},
    {"node": "F7", "method": "count_table", "title": "Defect rates", "duration_min": 5, "misconceptions": ["M-RATE-RAW"],
     "rows": [{"stage": "Factory A", "numerator": 12, "denominator": 400}, {"stage": "Factory B", "numerator": 15, "denominator": 600}]},
]
