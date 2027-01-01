"""Small on-CPU metric classifier. A prediction always requires user confirmation."""

import math
import re
from collections import Counter

EXAMPLES = {
    "outstanding loan balance": "principal unpaid debt owed remaining loans",
    "loan default rate": "borrowers defaulted failed repayments",
    "average waiting time": "typical wait minutes patients queued",
    "average length of stay": "inpatient hospitalization stay duration days",
    "treatment costs": "treatments expenses spending",
    "average order value": "typical purchase size mean revenue order",
    "gross revenue": "money earned total purchases turnover",
    "production yield": "good units accepted output",
    "defect rate": "rejected defective waste output",
    "average assessment score": "mean grade marks exams tests",
    "dropout rate": "students withdrawing courses",
    "employee attrition": "staff departures resignations turnover quit",
    "absenteeism": "absence missed shifts absent",
    "headcount": "number workers employed workforce size",
    "transportation cost": "freight shipping expense spent haulage",
    "shipment delays": "late deliveries days behind schedule",
    "sla breach rate": "tickets missed sla targets violations",
    "mean time to resolution": "typical hours resolving tickets",
    "gross profit": "profit margin before overhead earnings",
    "stock on hand": "inventory quantity available stock",
    "payment success rate": "successful payments approved transactions",
    "transaction volume": "number transactions processed attempted",
    "settlement duration": "time settle funds days",
}


def features(text):
    stop = set(
        "the our a what on in at to are was how much many did we have were is does for of total overall all show me please average".split()
    )
    for word in re.findall("[a-z]+", text.lower()):
        if word in stop:
            continue
        yield word.rstrip("s")
        for i in range(len(word) - 3):
            yield "#" + word[i : i + 4]


def predict(question, metrics):
    if len(question) > 250 or re.search(
        r"\d|\b(by|per|each|only|from|except|last|this|today|where|above|below|before|after|between|compare|not|without|and|or|excluding|since|quarter|week|month|year|east|west|north|south)\b",
        question,
        re.I,
    ):
        return []
    docs = {
        k: set(
            features(
                " ".join(
                    [
                        k,
                        str(v.get("table", "")),
                        str(v.get("column", "")),
                        EXAMPLES.get(k, ""),
                    ]
                )
            )
        )
        for k, v in metrics.items()
    }
    freq = Counter(term for doc in docs.values() for term in doc)
    query = set(features(question))

    def weight(t):
        return (0.15 if t.startswith("#") else 1.0) * (
            1 + math.log((1 + len(docs)) / (1 + freq[t]))
        ) ** 2

    def size(bag):
        return sum(weight(t) for t in bag)

    ranked = []
    for label, doc in docs.items():
        overlap = doc & query
        if not any(not t.startswith("#") for t in overlap):
            continue
        score = size(overlap) / math.sqrt(size(doc) * size(query))
        if score >= 0.16:
            ranked.append((score, label))
    ranked.sort(reverse=True)
    return (
        [label for score, label in ranked[:3] if score >= ranked[0][0] * 0.68]
        if ranked
        else []
    )
