"""Curated DEMO question bank, rubrics and blueprints. Keys live only in `scoring` (server-side)."""
from app.content.demo_lessons import SQL_SETUP

STUDENTS_SETUP = ("create table students(id integer primary key, name text);"
                  "create table submissions(id integer primary key, student_id integer, title text);"
                  "insert into students values (1,'Ravi'),(2,'Sita'),(3,'John');"
                  "insert into submissions values (10,1,'a'),(11,1,'b'),(12,3,'c');")


def q(ext, typ, node, text, *, co, btl, diff, dim="application", context="shop", transfer=False, options=None, key=None, answer=None,
      tolerance=0.0, accept=None, solution="", hints=None, tags=None, values=None, sql=None, rubric=None, marks=1.0, mode="both", params=None):
    stem = {"text": text}
    scoring = {"solution": solution}
    if options is not None:
        stem["options"] = options
        scoring["key"] = key
        scoring["distractor_tags"] = tags or {}
    if answer is not None:
        scoring.update({"answer": answer, "tolerance": tolerance, "distractor_values": values or {}})
    if accept is not None:
        scoring["accept"] = accept
    if sql:
        stem["schema"] = sql["schema"]
        stem["language"] = "sql"
        scoring.update({"setup_sql": sql["setup"], "expected_query": sql["expected"], "compare": "rows_unordered"})
    if params:
        scoring["params"] = params
    return {"external_id": ext, "type": typ, "knowledge_ids": [node], "co_code": co, "btl": btl, "difficulty": diff, "dimension": dim,
            "context": context, "is_transfer": transfer, "stem": stem, "scoring": scoring, "hints": hints or [], "rubric_id": rubric,
            "marks": marks, "mode": mode, "source": "demo bank (illustrative)", "duration_s": 90 if typ in ("mcq", "numeric") else 300}


ITEMS = [
    # F3 primary keys
    q("Q-F3-1", "mcq", "F3", "Which column should be the primary key of customers(id, name, email, city)?", co=None, btl=2, diff=1,
      dim="conceptual", options=["name", "id", "city", "email (it may change)"], key=[1], tags={"0": "M-PK-NAME"},
      solution="id is unique, stable and never null.", hints=["Could two rows share this value?"]),
    q("Q-F3-2", "mcq", "F3", "Two students are both called 'Asha'. What keeps their records apart?", co=None, btl=2, diff=1, dim="conceptual",
      context="college", options=["Their names", "Their roll numbers", "Their city"], key=[1], tags={"0": "M-PK-NAME"},
      solution="A unique roll number (primary key)."),
    q("Q-F3-3", "short", "F3", "In one sentence: what two rules must a primary key follow?", co=None, btl=2, diff=2, dim="explanation",
      accept=["unique", "null"], solution="It must be unique and never null.", rubric="R-EXPLAIN"),
    # F4 foreign keys
    q("Q-F4-1", "mcq", "F4", "orders(id, customer_id, amount) and customers(id, name). Which column is the foreign key?", co=None, btl=2, diff=1,
      dim="conceptual", options=["customers.id", "orders.customer_id", "orders.id", "customers.name"], key=[1], tags={"0": "M-FK-DIRECTION"},
      solution="orders.customer_id stores the customer's primary key."),
    q("Q-F4-2", "mcq", "F4", "Departments and employees: where does the foreign key go?", co=None, btl=3, diff=2, context="hr",
      options=["departments.employee_id", "employees.department_id", "Both tables", "Neither"], key=[1], tags={"0": "M-FK-DIRECTION"},
      solution="On the many side: employees.department_id.", transfer=True),
    q("Q-F4-3", "numeric", "F4", "Customer 1 has 2 orders and customer 2 has none. How many orders rows contain customer_id = 1?", co=None,
      btl=2, diff=1, answer=2, values={"1": "M-FK-DIRECTION"}, solution="2"),
    # W3.1 SQL joins
    q("Q-W3.1-1", "numeric", "W3.1", "customers: A(1), B(2). orders: 101→1, 102→1. How many rows does customers LEFT JOIN orders return?",
      co="CO2", btl=3, diff=2, answer=3, values={"2": "M-JOIN-INNER-DROP", "4": "M-JOIN-FANOUT"}, solution="A-101, A-102, B-NULL = 3",
      hints=["Every customer appears at least once in a LEFT JOIN.", "A has two matches."]),
    q("Q-W3.1-2", "mcq", "W3.1", "Marketing wants customers who have NEVER ordered. Which query?", co="CO2", btl=3, diff=2,
      options=["INNER JOIN orders", "LEFT JOIN orders … WHERE o.id IS NULL", "LEFT JOIN orders … WHERE o.amount > 0", "CROSS JOIN orders"],
      key=[1], tags={"0": "M-JOIN-INNER-DROP", "2": "M-JOIN-INNER-DROP"}, solution="Anti-join: LEFT JOIN then keep NULL matches.",
      hints=["Which join keeps customers without orders?"]),
    q("Q-W3.1-3", "numeric", "W3.1", "After customers LEFT JOIN orders (A has 2 orders, B none), what does COUNT(o.id) return for B?",
      co="CO2", btl=3, diff=2, answer=0, values={"1": "M-JOIN-COUNTSTAR"}, solution="0: COUNT(column) skips NULL."),
    q("Q-W3.1-4", "coding", "W3.1", "Write a query listing each customer's name and number of orders, including customers with none.",
      co="CO2", btl=3, diff=3, sql={"schema": "customers(id, name), orders(id, customer_id, amount)", "setup": SQL_SETUP,
                                    "expected": "select c.name, count(o.id) from customers c left join orders o on o.customer_id=c.id group by c.name"},
      solution="select c.name, count(o.id) from customers c left join orders o on o.customer_id = c.id group by c.name",
      hints=["Start FROM customers.", "Count a column from orders."], marks=2),
    q("Q-W3.1-transfer", "coding", "W3.1", "students(id, name) and submissions(id, student_id, title): list every student with their number of "
      "submissions, including students with none.", co="CO2", btl=3, diff=3, context="college", transfer=True,
      sql={"schema": "students(id, name), submissions(id, student_id, title)", "setup": STUDENTS_SETUP,
           "expected": "select s.name, count(sub.id) from students s left join submissions sub on sub.student_id=s.id group by s.name"},
      solution="select s.name, count(sub.id) from students s left join submissions sub on sub.student_id = s.id group by s.name", marks=2),
    q("Q-W3.1-5", "numeric", "W3.1", "A customer has credit_limit 1000 and 2 orders. After joining to orders, SUM(credit_limit) for that customer is?",
      co="CO2", btl=4, diff=3, dim="higher_reasoning", answer=2000, values={"1000": "M-JOIN-FANOUT"},
      solution="2000 — the limit repeats once per order (fan-out). That is why it is wrong to sum it after the join."),
    q("Q-W3.1-6", "numeric", "W3.1", "students: 3 rows; submissions: Ravi 2, Sita 0, John 1. Rows from students LEFT JOIN submissions?",
      co="CO2", btl=3, diff=3, context="college", transfer=True, answer=4, values={"3": "M-JOIN-INNER-DROP"}, solution="2 + 1 + 1 = 4"),
    q("Q-W3.1-explain", "short", "W3.1", "Explain why COUNT(*) gives the wrong order count for customers without orders after a LEFT JOIN.",
      co="CO2", btl=4, diff=3, dim="explanation", accept=["null", "count"], solution="The unmatched customer still has one row with NULLs; COUNT(*) counts it.",
      rubric="R-EXPLAIN", marks=2),
    # F7 rates
    q("Q-F7-1", "numeric", "F7", "45 of 60 students attended. Attendance rate in %?", co=None, btl=2, diff=1, context="college", answer=75,
      tolerance=0.01, solution="45 ÷ 60 = 75%"),
    q("Q-F7-2", "mcq", "F7", "Factory A: 12 defects in 400 units. Factory B: 15 in 600. Which has the lower defect rate?", co=None, btl=3, diff=2,
      context="factory", options=["A (fewer defects)", "B", "Same"], key=[1], tags={"0": "M-RATE-RAW"}, solution="A 3%, B 2.5%"),
    q("Q-F7-3", "numeric", "F7", "{n} of {d} trial users paid. Rate in % (one decimal)?", co=None, btl=2, diff=2, answer=None, tolerance=0.05,
      solution="n ÷ d × 100", params={"n": [18, 30, 42], "d": [120, 200, 240], "formula": "n / d * 100"}),
    # W7.2 funnel
    q("Q-W7.2-1", "numeric", "W7.2", "Visitors 2000 → sign-ups 400 → trials 120 → paid 30. Trial-to-paid conversion in %?", co="CO4", btl=3,
      diff=2, context="saas", answer=25, tolerance=0.01, values={"7.5": "M-DENOM", "1.5": "M-DENOM"}, solution="30 ÷ 120 = 25%",
      hints=["Use the previous stage as the denominator."]),
    q("Q-W7.2-2", "mcq", "W7.2", "Using the same funnel, which stage has the lowest conversion?", co="CO4", btl=4, diff=3, dim="higher_reasoning",
      context="saas", options=["Visitor → sign-up (20%)", "Sign-up → trial (30%)", "Trial → paid (25%)"], key=[0],
      tags={"2": "M-DENOM"}, solution="20% is the lowest stage rate."),
    q("Q-W7.2-3", "numeric", "W7.2", "Overall conversion from visitors (2000) to paid (30) in %?", co="CO4", btl=3, diff=2, context="saas",
      answer=1.5, tolerance=0.01, values={"25": "M-DENOM"}, solution="30 ÷ 2000 = 1.5%"),
    q("Q-W7.2-transfer", "numeric", "W7.2", "Admissions: enquiries 1500 → applications 450 → offers 180 → enrolments 90. Offer-to-enrolment "
      "conversion in %?", co="CO4", btl=3, diff=3, context="admissions", transfer=True, answer=50, tolerance=0.01,
      values={"6": "M-DENOM", "20": "M-DENOM"}, solution="90 ÷ 180 = 50%"),
    q("Q-W7.2-4", "numeric", "W7.2", "Admissions funnel above: which stage rate is the lowest? Enter it in %.", co="CO4", btl=4, diff=3,
      dim="higher_reasoning", context="admissions", transfer=True, answer=30, tolerance=0.01, solution="Applications 450 ÷ 1500 = 30%"),
    q("Q-W7.2-explain", "short", "W7.2", "Explain why 30 ÷ 400 is not the trial-to-paid conversion.", co="CO4", btl=4, diff=3, dim="explanation",
      context="saas", accept=["trial", "120"], solution="Paid users came from the 120 trial users, so the denominator is 120.", rubric="R-EXPLAIN",
      marks=2),
    q("Q-W7.2-case", "case", "W7.2", "A campaign doubled visitors but paid users stayed flat. Using the funnel, write a short memo: where is "
      "the leak and what would you test next?", co="CO4", btl=5, diff=4, dim="higher_reasoning", context="saas", rubric="R-CASE", marks=5,
      solution="Compute stage rates; identify the stage whose rate fell; propose one test with a measurable target."),
]

RUBRICS = [
    {"external_id": "R-EXPLAIN", "title": "Short explanation", "criteria": [
        {"id": "accuracy", "text": "States the correct reason", "max": 2, "dimension": "explanation"},
        {"id": "evidence", "text": "Refers to the specific rows or numbers", "max": 1, "dimension": "explanation"}]},
    {"external_id": "R-CASE", "title": "Analytics memo", "criteria": [
        {"id": "computation", "text": "Stage rates computed with correct denominators", "max": 2, "dimension": "application"},
        {"id": "diagnosis", "text": "Identifies the leaking stage with evidence", "max": 2, "dimension": "higher_reasoning"},
        {"id": "action", "text": "Proposes a measurable next test", "max": 1, "dimension": "higher_reasoning"}]},
]

BLUEPRINTS = [
    {"external_id": "DIAG-SQL", "title": "Joins readiness check", "kind": "diagnostic", "controlled": False, "duration_min": 10,
     "cells": [{"knowledge_id": "W3.1", "count": 2}, {"knowledge_id": "F4", "count": 2}, {"knowledge_id": "F3", "count": 2}]},
    {"external_id": "DIAG-KPI", "title": "Funnel readiness check", "kind": "diagnostic", "controlled": False, "duration_min": 10,
     "cells": [{"knowledge_id": "W7.2", "count": 2}, {"knowledge_id": "F7", "count": 2}]},
    {"external_id": "PRAC-W3.1", "title": "Joins practice", "kind": "micro", "controlled": False, "duration_min": 15, "max_attempts": None,
     "cells": [{"knowledge_id": "W3.1", "count": 4}]},
    {"external_id": "PRAC-W7.2", "title": "Funnel practice", "kind": "micro", "controlled": False, "duration_min": 15, "max_attempts": None,
     "cells": [{"knowledge_id": "W7.2", "count": 4}]},
    {"external_id": "MOD-2", "title": "Module 2 test (demo)", "kind": "module", "controlled": True, "duration_min": 30, "max_attempts": 1,
     "cells": [{"knowledge_id": "W3.1", "count": 3, "marks": 4}, {"knowledge_id": "F4", "count": 1, "marks": 1}], "total_marks": 5},
]
