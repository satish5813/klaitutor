"""DEMO assignments and a SQL lab for the joins and funnel concepts. Labelled demo; not an approved syllabus."""

SHOP = """create table customers(id integer primary key, name text);
create table orders(id integer primary key, customer_id integer, amount integer);
"""


def fixture(customers, orders) -> str:
    rows = "".join(f"insert into customers values({i},'{n}');\n" for i, n in customers)
    rows += "".join(f"insert into orders values({i},{c},{a});\n" for i, c, a in orders)
    return SHOP + rows


GROUPS = {
    "basic": fixture([(1, "Asha"), (2, "Bala")], [(101, 1, 500), (102, 1, 200)]),
    "nobody_missing": fixture([(1, "Asha"), (2, "Bala")], [(101, 1, 500), (102, 2, 200)]),
    "many_orders": fixture([(1, "Asha"), (2, "Bala"), (3, "Chitra")], [(101, 1, 50), (102, 1, 60), (103, 1, 70), (104, 3, 10)]),
    "empty_orders": fixture([(1, "Asha"), (2, "Bala")], []),
}
ROWS = {"id": "row_simulation", "node": "W3.1"}

RUBRICS = [
    {"external_id": "R-LAB-JOINS", "title": "Joins lab", "criteria": [
        {"id": "t1", "text": "Order counts include customers with no orders", "max": 3, "dimension": "application", "task": "t1"},
        {"id": "t2", "text": "Finds customers who never ordered", "max": 2, "dimension": "application", "task": "t2"},
        {"id": "explain", "text": "Explains why the join choice matters", "max": 1, "dimension": "explanation"}]},
]

ASSIGNMENTS = [
    {"external_id": "LAB-JOINS", "title": "Lab: joins that keep everyone (demo)", "kind": "lab", "node_ids": ["W3.1"], "rubric": "R-LAB-JOINS",
     "max_revisions": 1, "settings": {"ai_feedback": False, "viva": True},
     "brief": "Write two SELECT queries against the shop tables. Run them against the visible check as often as you like; hidden checks run "
              "when you press Run too, but only show pass or fail. Add a short note explaining your join choice.",
     "lab": {"tasks": [
         {"id": "t1", "prompt": "List every customer's name with their number of orders. Customers with no orders must show 0.",
          "schema": "customers(id, name), orders(id, customer_id, amount)",
          "expected_query": "select c.name, count(o.id) from customers c left join orders o on o.customer_id = c.id group by c.id, c.name",
          "groups": [
              {"id": "basic", "label": "Two customers, one without orders", "visible": True, "setup": GROUPS["basic"],
               "remediation": {**ROWS, "text": "A customer without orders disappeared or got 1: keep them with LEFT JOIN and count o.id, not *."}},
              {"id": "nobody_missing", "label": "Everyone has ordered", "visible": False, "setup": GROUPS["nobody_missing"],
               "remediation": {**ROWS, "text": "Check the join condition matches orders to the right customer."}},
              {"id": "many_orders", "label": "Several orders per customer", "visible": False, "setup": GROUPS["many_orders"],
               "remediation": {"node": "W3.1", "id": "trace", "text": "Group by the customer so each appears once with a count."}}]},
         {"id": "t2", "prompt": "List the names of customers who have never placed an order.",
          "schema": "customers(id, name), orders(id, customer_id, amount)",
          "expected_query": "select c.name from customers c left join orders o on o.customer_id = c.id where o.id is null",
          "groups": [
              {"id": "basic", "label": "One customer without orders", "visible": True, "setup": GROUPS["basic"],
               "remediation": {**ROWS, "text": "Unmatched rows have NULL on the orders side: filter on o.id IS NULL after a LEFT JOIN."}},
              {"id": "empty_orders", "label": "No orders at all", "visible": False, "setup": GROUPS["empty_orders"],
               "remediation": {**ROWS, "text": "With no orders every customer should be listed."}}]}]}},
    {"external_id": "CASE-FUNNEL", "title": "Case memo: where does the funnel leak? (demo)", "kind": "case", "node_ids": ["W7.2"], "rubric": "R-CASE",
     "max_revisions": 1, "settings": {"ai_feedback": True, "viva": False, "file_types": ["pdf", "docx", "xlsx", "csv"], "max_files": 3},
     "brief": "A store's funnel last week: 12,000 visits → 3,000 product views → 600 carts → 150 orders. Write a short memo (about 200 words): "
              "compute each stage's conversion rate, say which stage leaks most and why you think so, and propose one measurable test. "
              "You may attach a spreadsheet with your working."},
    {"external_id": "WRITE-COUNT", "title": "Explain it: COUNT after a LEFT JOIN (demo)", "kind": "written", "node_ids": ["W3.1"], "rubric": "R-EXPLAIN",
     "max_revisions": 2, "settings": {"ai_feedback": True, "viva": False},
     "brief": "In 80–120 words, explain to a classmate why COUNT(*) reports 1 for a customer with no orders after a LEFT JOIN, "
              "and what to count instead. Refer to the actual rows."},
]
