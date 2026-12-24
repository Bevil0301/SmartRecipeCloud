from collections import defaultdict
from backend.shared.category_classifier import CATEGORIES, get_category_label
from backend.shared.cloud_clients import DynamoDBStore
from backend.shared.http_utils import error_response, extract_user_id, json_response


def lambda_handler(event: dict, context=None) -> dict:
    user_id = extract_user_id(event)
    if not user_id:
        return error_response(401, "Yêu cầu xác thực người dùng hợp lệ.")

    query_params = event.get("queryStringParameters") or {}
    requested_month = str(query_params.get("month") or "").strip()
    store = DynamoDBStore()

    user = store.get_user(user_id)
    monthly_budget = int(user.get("monthly_budget", 5000000)) if user else 5000000

    all_receipts = store.list_receipts(user_id=user_id)

    if requested_month and requested_month.upper() != "ALL":
        target_receipts = [
            r for r in all_receipts if str(r.get("receipt_date") or r.get("date") or "").startswith(requested_month)
        ]
        response_month = requested_month
    else:
        target_receipts = all_receipts
        response_month = "ALL"

    total_spent = sum(int(r.get("total_amount") or r.get("total") or 0) for r in target_receipts)
    receipt_count = len(target_receipts)
    remaining_budget = monthly_budget - total_spent
    budget_usage_pct = round((total_spent / monthly_budget) * 100, 1) if monthly_budget > 0 else 0.0
    avg_receipt_amount = round(total_spent / receipt_count) if receipt_count > 0 else 0

    category_totals = {code: {"total": 0, "count": 0} for code in CATEGORIES}
    merchant_totals: dict[str, dict] = defaultdict(lambda: {"total": 0, "count": 0})

    for rcpt in target_receipts:
        amount = int(rcpt.get("total_amount") or rcpt.get("total") or 0)
        cat = str(rcpt.get("category") or "OTHER").upper()
        if cat not in category_totals:
            cat = "OTHER"
        category_totals[cat]["total"] += amount
        category_totals[cat]["count"] += 1

        merchant = str(rcpt.get("merchant_name") or rcpt.get("merchant") or "Không xác định").strip()
        merchant_totals[merchant]["total"] += amount
        merchant_totals[merchant]["count"] += 1

    by_category = []
    for cat_code, stats in category_totals.items():
        pct = round((stats["total"] / total_spent) * 100, 1) if total_spent > 0 else 0.0
        by_category.append(
            {
                "category": cat_code,
                "category_label": get_category_label(cat_code),
                "total": stats["total"],
                "count": stats["count"],
                "percentage": pct,
            }
        )
    by_category.sort(key=lambda item: item["total"], reverse=True)

    month_buckets: dict[str, dict] = defaultdict(lambda: {"total": 0, "count": 0})
    for rcpt in all_receipts:
        date_str = str(rcpt.get("receipt_date") or rcpt.get("date") or "")
        if len(date_str) >= 7:
            ym = date_str[:7]
            amount = int(rcpt.get("total_amount") or rcpt.get("total") or 0)
            month_buckets[ym]["total"] += amount
            month_buckets[ym]["count"] += 1

    monthly_trend = [
        {"month": ym, "total": data["total"], "count": data["count"]}
        for ym, data in sorted(month_buckets.items())
    ][-6:]

    top_merchants = [
        {"merchant_name": name, "total": data["total"], "count": data["count"]}
        for name, data in sorted(merchant_totals.items(), key=lambda pair: pair[1]["total"], reverse=True)
    ][:5]

    return json_response(
        200,
        {
            "month": response_month,
            "monthly_budget": monthly_budget,
            "total_spent": total_spent,
            "remaining_budget": remaining_budget,
            "budget_usage_pct": budget_usage_pct,
            "receipt_count": receipt_count,
            "avg_receipt_amount": avg_receipt_amount,
            "by_category": by_category,
            "monthly_trend": monthly_trend,
            "top_merchants": top_merchants,
        },
    )
