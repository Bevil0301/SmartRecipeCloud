import re
import unicodedata

CATEGORIES = {
    "FOOD_BEVERAGE": "Ăn uống & Đồ uống",
    "GROCERIES": "Siêu thị & Nhu yếu phẩm",
    "TRANSPORT": "Di chuyển & Xăng xe",
    "UTILITIES": "Hóa đơn & Tiện ích",
    "OTHER": "Khác",
}

CATEGORY_KEYWORDS = {
    "FOOD_BEVERAGE": [
        "coffee",
        "highland",
        "phuc long",
        "restaurant",
        "quan an",
        "tra sua",
        "com tam",
        "pho",
        "bun",
        "cafe",
        "katinat",
        "caffe",
        "mocha",
        "latte",
        "espresso",
        "starbucks",
        "mon nuoc",
        "nha hang",
        "bakery",
        "pizza",
        "burger",
        "sushi",
        "kfc",
        "lotteria",
        "gong cha",
        "tocotoco",
        "the coffee house",
        "cong ca phe",
        "tra",
        "nuoc ep",
        "sinh to",
        "banh mi",
        "com",
        "hu tieu",
    ],
    "GROCERIES": [
        "winmart",
        "coopmart",
        "co.opmart",
        "bach hoa xanh",
        "circle k",
        "gs25",
        "familymart",
        "emart",
        "mini stop",
        "sieu thi",
        "ministop",
        "7-eleven",
        "lotte mart",
        "aeon",
        "big c",
        "go!",
        "mega market",
    ],
    "TRANSPORT": [
        "grab",
        "be",
        "petrolimex",
        "parking",
        "ve xe",
        "xang",
        "pvoil",
        "xang dau",
        "bai xe",
        "vetc",
        "xanh sm",
        "taxi",
        "mai linh",
        "vinasun",
        "vexe",
        "bus",
        "metro",
        "tram thu phi",
    ],
    "UTILITIES": [
        "evn",
        "internet",
        "viettel",
        "nuoc",
        "dien thoai",
        "fpt telecom",
        "vnpt",
        "sawaco",
        "dien luc",
        "cap nuoc",
        "mobifone",
        "vinaphone",
        "tien dien",
        "tien nuoc",
        "cap quang",
    ],
}


def normalize_vietnamese_text(text: str) -> str:
    if not text:
        return ""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    collapsed = re.sub(r"\s+", " ", stripped).strip().lower()
    return collapsed


def get_category_label(category_code: str) -> str:
    return CATEGORIES.get(category_code, CATEGORIES["OTHER"])


def classify_receipt(merchant_name: str = "", items: list | None = None, raw_text: str = "") -> dict:
    item_names = []
    if items:
        for item in items:
            if isinstance(item, dict):
                name = str(item.get("name", ""))
                if name:
                    item_names.append(name)
            elif isinstance(item, str):
                item_names.append(item)

    combined = " ".join([merchant_name or "", " ".join(item_names), raw_text or ""])
    normalized = normalize_vietnamese_text(combined)

    scores = {}
    matches_by_cat = {}

    for category_code, keywords in CATEGORY_KEYWORDS.items():
        matched = []
        for kw in keywords:
            if len(kw) <= 3:
                suffix = r"\b" if kw[-1].isalnum() else r""
                pattern = r"\b" + re.escape(kw) + suffix
                if re.search(pattern, normalized):
                    matched.append(kw)
            else:
                if kw in normalized:
                    matched.append(kw)
        if matched:
            scores[category_code] = len(matched)
            matches_by_cat[category_code] = matched

    if not scores:
        return {
            "category": "OTHER",
            "category_label": CATEGORIES["OTHER"],
            "matched_keywords": [],
        }

    best_category = max(scores.keys(), key=lambda cat: scores[cat])
    return {
        "category": best_category,
        "category_label": CATEGORIES[best_category],
        "matched_keywords": matches_by_cat[best_category],
    }
