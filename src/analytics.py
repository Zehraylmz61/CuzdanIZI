import calendar
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

from src.store import connect, all_expenses
from src.text import normalize


def today():
    return datetime.now(ZoneInfo("Europe/Istanbul")).date()


def shift_month(day, count):
    index = day.year * 12 + day.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def summary(start: str | None = None, end: str | None = None, category: str | None = None, description_term: str | None = None,user_id=None):
    clauses, args = ['d.user_id IS ?'], [user_id]
    if start:
        clauses.append("d.date >= ?")
        args.append(start)
    if end:
        clauses.append("d.date <= ?")
        args.append(end)
    if category:
        clauses.append("e.category = ?")
        args.append(category)
    if description_term:
        terms = [description_term, "fiber", "superonline"] if description_term == "internet" else [description_term]
        clauses.append("(" + " OR ".join("norm(e.description) LIKE ?" for _ in terms) + ")")
        args.extend(f"%{t}%" for t in terms)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    join = " FROM expenses e JOIN documents d ON d.id=e.document_id" + where
    with connect() as db:
        totals = dict(db.execute("SELECT COALESCE(SUM(e.amount_cents),0) AS total_cents, COUNT(*) AS item_count, COUNT(DISTINCT d.id) AS document_count" + join, args).fetchone())
        categories = [dict(r) for r in db.execute("SELECT category, SUM(amount_cents) AS total_cents" + join + " GROUP BY category ORDER BY total_cents DESC", args)]
        months = [dict(r) for r in db.execute("SELECT substr(d.date,1,7) AS month, SUM(amount_cents) AS total_cents" + join + " GROUP BY month ORDER BY month", args)]
        highest = db.execute("SELECT e.description, e.amount_cents, d.date, e.category" + join + " ORDER BY amount_cents DESC LIMIT 1", args).fetchone()
    return {**totals, "categories": categories, "months": months, "highest": dict(highest) if highest else None, "start": start, "end": end, "category": category, "description_term": description_term}


def question_facts(question, reference=None,user_id=None):
    reference = reference or today()
    q = normalize(question)
    start = end = None
    current_start = reference.replace(day=1)
    if "son uc ay" in q or "son 3 ay" in q:
        start, end = shift_month(reference, -2).isoformat(), reference.isoformat()
    elif "gecen ay" in q and not any(w in q for w in ["gore", "karsilastir", "art", "degis", "fark"]):
        previous = shift_month(reference, -1)
        start = previous.isoformat()
        end = date(previous.year, previous.month, calendar.monthrange(previous.year, previous.month)[1]).isoformat()
    elif any(w in q for w in ["bu ay", "gecen ay", "aylik", "art", "degis", "karsilastir"]):
        start, end = current_start.isoformat(), reference.isoformat()
    aliases = {"gida": "Gıda", "market": "Gıda", "meyve": "Gıda", "restoran": "Restoran", "ulasim": "Ulaşım", "fatura": "Fatura", "internet": "Fatura", "elektrik": "Fatura", "saglik": "Sağlık", "egitim": "Eğitim", "giyim": "Giyim", "eglence": "Eğlence", "temizlik": "Ev ve temizlik"}
    if 'diger kategori' in q or 'diger harcama' in q:category='Diğer'
    elif 'aksesuar' in q:category='Aksesuar'
    else:category = next((v for k, v in aliases.items() if k in q), None)
    term = next((t for t in ["internet", "elektrik", "dogalgaz"] if t in q), None)
    facts = summary(start, end, category, term,user_id=user_id)
    facts["scope_note"] = f"Hesaplama açıklamasında {term} geçen kalemlerle sınırlıdır." if term else None
    if any(w in q for w in ["gecen aya gore", "art", "degis", "karsilastir", "fark"]):
        previous = shift_month(reference, -1)
        previous_end = date(previous.year, previous.month, calendar.monthrange(previous.year, previous.month)[1]).isoformat()
        old = summary(previous.isoformat(), previous_end, category, term,user_id=user_id)
        current = summary(current_start.isoformat(), reference.isoformat(), category, term,user_id=user_id)
        facts["comparison"] = {"previous_cents": old["total_cents"], "current_cents": current["total_cents"], "difference_cents": current["total_cents"]-old["total_cents"], "percent": round((current["total_cents"]-old["total_cents"]) / old["total_cents"] * 100, 2) if old["total_cents"] else None, "note": "İçinde bulunduğumuz ay bugüne kadar, önceki ayın tamamıyla karşılaştırılır."}
    if any(w in q for w in ["normal", "anomali", "supheli"]):
        facts["anomalies"] = [r for r in all_expenses(user_id=user_id) if r["anomaly"]["is_anomaly"] and (not start or r["date"] >= start) and (not end or r["date"] <= end) and (not category or r["category"] == category)]
    if "aylik" in q or "aylar" in q:
        facts["trend"] = summary(category=category, description_term=term,user_id=user_id)["months"]
    return facts
