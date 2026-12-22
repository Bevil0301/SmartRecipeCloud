import hashlib
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

FONT_REGULAR = "C:/Windows/Fonts/arial.ttf"
FONT_BOLD = "C:/Windows/Fonts/arialbd.ttf"
FONT_MONO = "C:/Windows/Fonts/consola.ttf"

SAMPLE_SPECS = [
    {
        "file_name": "01_highlands_coffee.png",
        "category": "FOOD_BEVERAGE",
        "merchant": "Highlands Coffee - Nguyễn Huệ",
        "address": "135 Nguyễn Huệ, Quận 1, TP.HCM",
        "phone": "1900 1755",
        "invoice_no": "HC-20260912-0142",
        "date": "2026-09-12",
        "time": "09:18",
        "payment_method": "Ví MoMo",
        "confidence_merchant": 97.5,
        "confidence_date": 96.8,
        "confidence_total": 98.2,
        "blur": False,
        "items": [
            {"name": "Phin Sữa Đá (L)", "quantity": 1, "unit_price": 45000},
            {"name": "Trà Sen Vàng (M)", "quantity": 1, "unit_price": 55000},
            {"name": "Bánh Mì Que Pate", "quantity": 2, "unit_price": 19000},
        ],
    },
    {
        "file_name": "02_winmart_groceries.png",
        "category": "GROCERIES",
        "merchant": "WinMart+ Lê Văn Sỹ",
        "address": "248 Lê Văn Sỹ, Quận 3, TP.HCM",
        "phone": "028 7106 6868",
        "invoice_no": "WM-20260924-0891",
        "date": "2026-09-24",
        "time": "18:42",
        "payment_method": "Thẻ ATM Nội địa",
        "confidence_merchant": 96.4,
        "confidence_date": 95.9,
        "confidence_total": 97.6,
        "blur": False,
        "items": [
            {"name": "Sữa tươi Vinamilk 1L", "quantity": 2, "unit_price": 34000},
            {"name": "Trứng gà ta vỉ 10 quả", "quantity": 1, "unit_price": 38000},
            {"name": "Gạo ST25 túi 2kg", "quantity": 1, "unit_price": 89000},
            {"name": "Nước mắm Nam Ngư 750ml", "quantity": 1, "unit_price": 50000},
        ],
    },
    {
        "file_name": "03_petrolimex_transport.png",
        "category": "TRANSPORT",
        "merchant": "Cửa hàng Xăng dầu Petrolimex Số 12",
        "address": "412 Điện Biên Phủ, Bình Thạnh, TP.HCM",
        "phone": "028 3899 1122",
        "invoice_no": "PLX-20261005-0317",
        "date": "2026-10-05",
        "time": "07:55",
        "payment_method": "Tiền mặt",
        "confidence_merchant": 95.8,
        "confidence_date": 96.2,
        "confidence_total": 97.1,
        "blur": False,
        "items": [
            {"name": "Xăng RON 95-III (4.5 Lít)", "quantity": 1, "unit_price": 98000},
            {"name": "Nhớt xe máy Castrol Power1", "quantity": 1, "unit_price": 67000},
        ],
    },
    {
        "file_name": "04_evn_electricity.png",
        "category": "UTILITIES",
        "merchant": "Điện lực TP.HCM - EVN HCMC",
        "address": "35 Tôn Đức Thắng, Quận 1, TP.HCM",
        "phone": "1900 545454",
        "invoice_no": "EVN-20261018-7741",
        "date": "2026-10-18",
        "time": "14:10",
        "payment_method": "Chuyển khoản VNPay",
        "confidence_merchant": 97.2,
        "confidence_date": 96.5,
        "confidence_total": 98.0,
        "blur": False,
        "items": [
            {"name": "Tiền điện sinh hoạt (185 kWh)", "quantity": 1, "unit_price": 465000},
            {"name": "Phí dịch vụ thu hộ", "quantity": 1, "unit_price": 20000},
        ],
    },
    {
        "file_name": "05_phuc_long_coffee.png",
        "category": "FOOD_BEVERAGE",
        "merchant": "Phúc Long Coffee & Tea - Bitexco",
        "address": "02 Hải Triều, Quận 1, TP.HCM",
        "phone": "028 6263 0377",
        "invoice_no": "PL-20261029-0529",
        "date": "2026-10-29",
        "time": "15:30",
        "payment_method": "Thẻ Visa",
        "confidence_merchant": 96.9,
        "confidence_date": 95.4,
        "confidence_total": 97.3,
        "blur": False,
        "items": [
            {"name": "Trà Đào Cam Sả (L)", "quantity": 1, "unit_price": 55000},
            {"name": "Trà Sữa Ô Long (L)", "quantity": 1, "unit_price": 59000},
            {"name": "Bánh Croissant Bơ Pháp", "quantity": 1, "unit_price": 55000},
        ],
    },
    {
        "file_name": "06_coopmart_groceries.png",
        "category": "GROCERIES",
        "merchant": "Siêu thị Co.opmart Lý Thường Kiệt",
        "address": "497 Hòa Hảo, Quận 10, TP.HCM",
        "phone": "028 3957 2525",
        "invoice_no": "CM-20261108-1124",
        "date": "2026-11-08",
        "time": "17:20",
        "payment_method": "Ví ZaloPay",
        "confidence_merchant": 96.1,
        "confidence_date": 95.8,
        "confidence_total": 96.9,
        "blur": False,
        "items": [
            {"name": "Thịt heo ba rọi khay 500g", "quantity": 1, "unit_price": 95000},
            {"name": "Rau cải ngọt VietGAP 500g", "quantity": 2, "unit_price": 22000},
            {"name": "Dầu ăn Simply 1L", "quantity": 1, "unit_price": 68000},
            {"name": "Nước rửa chén Sunlight 1.5kg", "quantity": 1, "unit_price": 105000},
        ],
    },
    {
        "file_name": "07_grab_transport.png",
        "category": "TRANSPORT",
        "merchant": "Biên lai Cước xe GrabCar",
        "address": "Quận 1 -> Sân bay Tân Sơn Nhất, TP.HCM",
        "phone": "028 7108 7108",
        "invoice_no": "GRB-20261119-6630",
        "date": "2026-11-19",
        "time": "06:15",
        "payment_method": "Ví GrabPay",
        "confidence_merchant": 95.5,
        "confidence_date": 96.1,
        "confidence_total": 97.4,
        "blur": False,
        "items": [
            {"name": "Cước di chuyển GrabCar 4 chỗ", "quantity": 1, "unit_price": 175000},
            {"name": "Phí vào cổng sân bay", "quantity": 1, "unit_price": 20000},
        ],
    },
    {
        "file_name": "08_viettel_internet.png",
        "category": "UTILITIES",
        "merchant": "Tập đoàn Viễn thông Viettel",
        "address": "285 Cách Mạng Tháng 8, Quận 10, TP.HCM",
        "phone": "1800 8119",
        "invoice_no": "VT-20261127-9045",
        "date": "2026-11-27",
        "time": "10:05",
        "payment_method": "Viettel Money",
        "confidence_merchant": 96.8,
        "confidence_date": 95.7,
        "confidence_total": 97.9,
        "blur": False,
        "items": [
            {"name": "Cước Internet FiberVNN Tháng 11", "quantity": 1, "unit_price": 220000},
            {"name": "Gói truyền hình TV360", "quantity": 1, "unit_price": 40000},
        ],
    },
    {
        "file_name": "09_katinat_blurry.png",
        "category": "FOOD_BEVERAGE",
        "merchant": "Katinat Saigon Kafe - Đồng Khởi",
        "address": "91 Đồng Khởi, Quận 1, TP.HCM",
        "phone": "028 7300 1009",
        "invoice_no": "KT-20261204-0418",
        "date": "2026-12-04",
        "time": "16:45",
        "payment_method": "Tiền mặt",
        "confidence_merchant": 76.2,
        "confidence_date": 74.8,
        "confidence_total": 78.2,
        "blur": True,
        "items": [
            {"name": "Bơ Già Dừa Non", "quantity": 1, "unit_price": 65000},
            {"name": "Trà Sữa Chôm Chôm", "quantity": 1, "unit_price": 59000},
        ],
    },
    {
        "file_name": "10_fahasa_bookstore.png",
        "category": "OTHER",
        "merchant": "Nhà sách Fahasa - Nguyễn Huệ",
        "address": "40 Nguyễn Huệ, Quận 1, TP.HCM",
        "phone": "028 3822 5797",
        "invoice_no": "FHS-20261215-2219",
        "date": "2026-12-15",
        "time": "19:12",
        "payment_method": "Thẻ Mastercard",
        "confidence_merchant": 96.7,
        "confidence_date": 96.3,
        "confidence_total": 97.5,
        "blur": False,
        "items": [
            {"name": "Sổ tay bìa da A5 cao cấp", "quantity": 1, "unit_price": 85000},
            {"name": "Bút gel Thiên Long (Hộp 5)", "quantity": 1, "unit_price": 45000},
            {"name": "Sách Kiến trúc Đám mây AWS", "quantity": 1, "unit_price": 155000},
        ],
    },
]


def format_vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".")


def draw_receipt(spec: dict, output_path: Path) -> None:
    width = 620
    items = spec["items"]
    height = 680 + len(items) * 56
    paper_color = (250, 248, 242)
    ink_color = (28, 30, 32)
    muted_color = (95, 98, 102)

    img = Image.new("RGB", (width, height), paper_color)
    draw = ImageDraw.Draw(img)

    font_title = ImageFont.truetype(FONT_BOLD, 24)
    font_sub = ImageFont.truetype(FONT_REGULAR, 16)
    font_bold = ImageFont.truetype(FONT_BOLD, 17)
    font_item = ImageFont.truetype(FONT_REGULAR, 17)
    font_mono = ImageFont.truetype(FONT_MONO, 16)
    font_total = ImageFont.truetype(FONT_BOLD, 22)

    y = 32
    draw.text((width // 2, y), spec["merchant"], font=font_title, fill=ink_color, anchor="mt")
    y += 38
    draw.text((width // 2, y), spec["address"], font=font_sub, fill=muted_color, anchor="mt")
    y += 24
    draw.text((width // 2, y), f"Hotline: {spec['phone']}", font=font_sub, fill=muted_color, anchor="mt")
    y += 32

    draw.line([(36, y), (width - 36, y)], fill=muted_color, width=2)
    y += 18

    draw.text((width // 2, y), "HÓA ĐƠN BÁN LẺ", font=font_bold, fill=ink_color, anchor="mt")
    y += 32

    draw.text((40, y), f"Số HĐ: {spec['invoice_no']}", font=font_mono, fill=ink_color)
    y += 24
    draw.text((40, y), f"Ngày: {spec['date']}   Giờ: {spec['time']}", font=font_mono, fill=ink_color)
    y += 24
    draw.text((40, y), f"Thanh toán: {spec['payment_method']}", font=font_mono, fill=ink_color)
    y += 28

    draw.line([(36, y), (width - 36, y)], fill=muted_color, width=1)
    y += 14

    draw.text((40, y), "Món hàng", font=font_bold, fill=ink_color)
    draw.text((340, y), "SL", font=font_bold, fill=ink_color, anchor="rt")
    draw.text((455, y), "Đơn giá", font=font_bold, fill=ink_color, anchor="rt")
    draw.text((580, y), "Thành tiền", font=font_bold, fill=ink_color, anchor="rt")
    y += 28

    draw.line([(36, y), (width - 36, y)], fill=muted_color, width=1)
    y += 14

    total_amount = 0
    for item in items:
        line_total = item["quantity"] * item["unit_price"]
        total_amount += line_total
        draw.text((40, y), item["name"], font=font_item, fill=ink_color)
        y += 24
        draw.text((340, y), str(item["quantity"]), font=font_mono, fill=muted_color, anchor="rt")
        draw.text((455, y), format_vnd(item["unit_price"]), font=font_mono, fill=muted_color, anchor="rt")
        draw.text((580, y), format_vnd(line_total), font=font_mono, fill=ink_color, anchor="rt")
        y += 30

    y += 6
    draw.line([(36, y), (width - 36, y)], fill=muted_color, width=2)
    y += 18

    vat_included = round(total_amount * 0.08)
    subtotal_before_vat = total_amount - vat_included
    draw.text((40, y), "Tạm tính (chưa VAT):", font=font_item, fill=muted_color)
    draw.text((580, y), f"{format_vnd(subtotal_before_vat)} VND", font=font_mono, fill=muted_color, anchor="rt")
    y += 26
    draw.text((40, y), "Thuế GTGT (VAT 8% đã gồm):", font=font_item, fill=muted_color)
    draw.text((580, y), f"{format_vnd(vat_included)} VND", font=font_mono, fill=muted_color, anchor="rt")
    y += 32

    draw.text((40, y), "TỔNG CỘNG:", font=font_total, fill=ink_color)
    draw.text((580, y), f"{format_vnd(total_amount)} VND", font=font_total, fill=ink_color, anchor="rt")
    y += 46

    draw.line([(36, y), (width - 36, y)], fill=muted_color, width=1)
    y += 20

    barcode_seed = sum(ord(ch) for ch in spec["invoice_no"])
    bx = 110
    while bx < width - 110:
        bar_w = ((barcode_seed + bx) % 4) + 1
        gap_w = ((barcode_seed * 3 + bx) % 4) + 2
        draw.rectangle([bx, y, bx + bar_w, y + 48], fill=ink_color)
        bx += bar_w + gap_w
    y += 58

    draw.text((width // 2, y), spec["invoice_no"], font=font_mono, fill=muted_color, anchor="mt")
    y += 28
    draw.text((width // 2, y), "Cảm ơn quý khách và hẹn gặp lại!", font=font_sub, fill=ink_color, anchor="mt")

    if spec["blur"]:
        img = img.filter(ImageFilter.GaussianBlur(radius=2.1))
        img = ImageEnhance.Contrast(img).enhance(0.55)
        img = ImageEnhance.Brightness(img).enhance(1.08)

    img.save(output_path, format="PNG")


def build_textract_expense_document(spec: dict) -> dict:
    items = spec["items"]
    total_amount = sum(item["quantity"] * item["unit_price"] for item in items)
    line_items = []
    for item in items:
        line_total = item["quantity"] * item["unit_price"]
        line_items.append(
            {
                "LineItemExpenseFields": [
                    {
                        "Type": {"Text": "ITEM", "Confidence": spec["confidence_merchant"]},
                        "ValueDetection": {"Text": item["name"], "Confidence": spec["confidence_merchant"]},
                    },
                    {
                        "Type": {"Text": "QUANTITY", "Confidence": spec["confidence_date"]},
                        "ValueDetection": {"Text": str(item["quantity"]), "Confidence": spec["confidence_date"]},
                    },
                    {
                        "Type": {"Text": "UNIT_PRICE", "Confidence": spec["confidence_total"]},
                        "ValueDetection": {"Text": format_vnd(item["unit_price"]), "Confidence": spec["confidence_total"]},
                    },
                    {
                        "Type": {"Text": "PRICE", "Confidence": spec["confidence_total"]},
                        "ValueDetection": {"Text": format_vnd(line_total), "Confidence": spec["confidence_total"]},
                    },
                ]
            }
        )

    summary_fields = [
        {
            "Type": {"Text": "VENDOR_NAME", "Confidence": spec["confidence_merchant"]},
            "ValueDetection": {"Text": spec["merchant"], "Confidence": spec["confidence_merchant"]},
        },
        {
            "Type": {"Text": "INVOICE_RECEIPT_DATE", "Confidence": spec["confidence_date"]},
            "ValueDetection": {"Text": spec["date"], "Confidence": spec["confidence_date"]},
        },
        {
            "Type": {"Text": "INVOICE_RECEIPT_ID", "Confidence": spec["confidence_date"]},
            "ValueDetection": {"Text": spec["invoice_no"], "Confidence": spec["confidence_date"]},
        },
        {
            "Type": {"Text": "TOTAL", "Confidence": spec["confidence_total"]},
            "ValueDetection": {"Text": f"{format_vnd(total_amount)} VND", "Confidence": spec["confidence_total"]},
        },
        {
            "Type": {"Text": "CURRENCY", "Confidence": 99.1 if not spec["blur"] else 81.5},
            "ValueDetection": {"Text": "VND", "Confidence": 99.1 if not spec["blur"] else 81.5},
        },
    ]

    return {
        "DocumentMetadata": {"Pages": 1},
        "ExpenseDocuments": [
            {
                "ExpenseIndex": 1,
                "SummaryFields": summary_fields,
                "LineItemGroups": [
                    {
                        "LineItemGroupIndex": 1,
                        "LineItems": line_items,
                    }
                ],
                "BlocksCount": 24 + len(items) * 6,
            }
        ],
    }


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    samples_output = []

    for spec in SAMPLE_SPECS:
        png_path = base_dir / spec["file_name"]
        draw_receipt(spec, png_path)
        sha256_hash = hashlib.sha256(png_path.read_bytes()).hexdigest()
        total_amount = sum(item["quantity"] * item["unit_price"] for item in spec["items"])
        avg_confidence = round(
            (spec["confidence_merchant"] + spec["confidence_date"] + spec["confidence_total"]) / 3.0,
            2,
        )
        samples_output.append(
            {
                "file_name": spec["file_name"],
                "sha256": sha256_hash,
                "expected_category": spec["category"],
                "expected_merchant": spec["merchant"],
                "expected_date": spec["date"],
                "expected_total": total_amount,
                "expected_confidence": avg_confidence,
                "is_low_confidence": spec["blur"],
                "textract_response": build_textract_expense_document(spec),
            }
        )

    output_json = base_dir / "expected_results.json"
    output_json.write_text(
        json.dumps({"samples": samples_output}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Generated {len(samples_output)} sample receipts and {output_json}")


if __name__ == "__main__":
    main()
