"""DEMO oral (viva) questions: definition → application → transfer per concept, each with one short follow-up.
`accept_any` is a list of keyword groups; an answer must hit one word from every group. Scoring reads only the words."""


def oral(ext, node, level, btl, text, accept, follow_up, te=None, context="shop"):
    return {"external_id": ext, "type": "oral", "knowledge_ids": [node], "btl": btl, "difficulty": btl, "dimension": "explanation",
            "context": context, "is_transfer": level == "transfer", "marks": {"definition": 1, "application": 2, "transfer": 2}[level],
            "mode": "both", "duration_s": 120, "source": "demo viva bank (illustrative)", "rubric_id": "R-EXPLAIN",
            "stem": {"text": text} | ({"translations": {"te": te}} if te else {}),
            "scoring": {"accept_any": accept, "solution": " / ".join(g[0] for g in accept), "level": level, "follow_up": follow_up}}


VIVA_ITEMS = [
    oral("V-W3.1-def", "W3.1", "definition", 2, "In your own words: what does a LEFT JOIN keep that an INNER JOIN drops?",
         [["left", "first", "all"], ["unmatched", "no match", "without", "missing", "not matched", "even if"]],
         "Think of a customer who never ordered. After each join, is that customer still in the result?",
         te="LEFT JOIN, INNER JOIN వదిలేసే ఏ వరుసలను ఉంచుతుంది? మీ మాటల్లో చెప్పండి."),
    oral("V-W3.1-app", "W3.1", "application", 3,
         "Customers A and B; only A has orders. After customers LEFT JOIN orders, what is in B's order columns, and what does COUNT(o.id) give for B?",
         [["null", "empty", "blank", "nothing"], ["0", "zero"]],
         "COUNT of a column skips one kind of value. Which kind, and what is left to count for B?"),
    oral("V-W3.1-tra", "W3.1", "transfer", 4,
         "A college has a students table and a submissions table. How would you list the students who submitted nothing?",
         [["left join", "left outer join", "not exists", "not in"], ["null", "not exists", "not in", "no submission"]],
         "Which join keeps every student, and what will the submission columns hold for students with no row?", context="college"),
    oral("V-W7.2-def", "W7.2", "definition", 2, "What is a stage conversion rate in a funnel?",
         [["previous", "prior", "entered", "reached", "before", "came in", "started"], ["divide", "divided", "over", "share", "percent", "percentage",
                                                                                         "ratio", "proportion", "out of", "fraction"]],
         "Which number goes at the bottom of the fraction: the top of the funnel, or the people who reached this stage?",
         te="ఫన్నెల్‌లో ఒక దశ మార్పిడి రేటు అంటే ఏమిటి?"),
    oral("V-W7.2-app", "W7.2", "application", 3, "500 people reached checkout and 125 of them paid. What is the checkout-to-payment rate?",
         [["25", "twenty five", "twenty-five", "quarter", "0.25", "one fourth"]],
         "What fraction of the 500 is 125?"),
    oral("V-W7.2-tra", "W7.2", "transfer", 4,
         "A hiring funnel: 200 applied, 40 were interviewed, 10 were hired. Which stage loses the largest share of people?",
         [["interview", "screen", "shortlist", "application"], ["80", "eighty", "20", "twenty", "one in five", "1 in 5"]],
         "Work out the share kept at each step: 40 of 200, then 10 of 40. Which share is smaller?", context="hiring"),
]
