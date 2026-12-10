import csv
import ftplib
import io
import os
import re

# Configuration
FTP_HOST = "ftp.waynereaves.net"
FTP_USER = os.environ["FTP_USER"]
FTP_PASS = os.environ["FTP_PASS"]
FTP_FILE_PATH = "/facebook/47684.csv"

STORE_CODE = "05428877199572202947"  # Huntsville Trucks GBP Store Code
CURRENCY = "USD"

OUTPUT_DIR = "public"
OUTPUT_TSV_PATH = os.path.join(OUTPUT_DIR, "huntsville_trucks_google_feed.tsv")

GOOGLE_HEADERS = [
    "id", "vin", "title", "google_product_category", "brand", "model", "year", "trim",
    "condition", "price", "mileage", "color", "body_style", "drivetrain",
    "image_link", "vehicle_fulfillment(option:store_code)",
    "link_template", "description"
]

ALLOWED_BODY_STYLES = {"suv", "truck", "sedan", "coupe", "minivan", "hatchback", "wagon", "convertible"}
ALLOWED_DRIVETRAINS = {"4WD", "AWD", "FWD", "RWD"}
EXCLUDED_COMMERCIAL_MODELS = ("F-450", "F450", "F-550", "F550", "F-650", "F650", "F-750", "F750")

def format_price(raw_price):
    digits = re.sub(r"[^\d.]", "", str(raw_price))
    if not digits or float(digits) <= 0:
        return ""
    return f"{float(digits):.2f} {CURRENCY}"

def clean_description(raw_desc, fallback_title):
    text = str(raw_desc or "").replace("\n", " ").replace("\r", " ")
    text = re.sub(r"\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}", "", text)
    text = re.sub(r"(?i)(no dealer or doc fees( ever)?!*|call us today!*|to schedule your vip test drive!*)", "", text)
    text = re.sub(r"\s+", " ", text).strip(" -•*!")
    return text if len(text) >= 15 else fallback_title

# 1. Download 47684.csv from Wayne Reaves FTP
buffer = io.BytesIO()
with ftplib.FTP(FTP_HOST, timeout=30) as ftp:
    ftp.login(user=FTP_USER, passwd=FTP_PASS)
    ftp.retrbinary(f"RETR {FTP_FILE_PATH}", buffer.write)

raw_text = buffer.getvalue().decode("utf-8-sig", errors="replace")
all_rows = list(csv.reader(io.StringIO(raw_text)))

header_idx = next(i for i, r in enumerate(all_rows) if r and r[0].strip() == "vehicle_id")
headers = [h.strip() for h in all_rows[header_idx]]
data_rows = all_rows[header_idx + 1:]
fixed_headers = [h for h in headers if h != "image[0].tag[0]"]

# 2. Write Google Merchant Center TSV into the public folder
os.makedirs(OUTPUT_DIR, exist_ok=True)
exported_count = 0

with open(OUTPUT_TSV_PATH, mode="w", encoding="utf-8", newline="") as out_file:
    writer = csv.DictWriter(out_file, fieldnames=GOOGLE_HEADERS, delimiter="\t")
    writer.writeheader()

    for raw_row in data_rows:
        if not raw_row or len(raw_row) < 15:
            continue

        row_headers = fixed_headers if len(raw_row) < len(headers) else headers
        row = dict(zip(row_headers, raw_row))

        if row.get("availability", "").strip().upper() != "AVAILABLE":
            continue
        model = row.get("model", "").strip()
        if any(com in model.upper() for com in EXCLUDED_COMMERCIAL_MODELS):
            continue

        vin = row.get("vin", "").strip()
        price = format_price(row.get("sale_price") or row.get("price") or "")
        image_url = row.get("image[0].url", "").strip()
        vdp_url = row.get("url", "").strip()

        if len(vin) != 17 or not price or not image_url.startswith("http") or not vdp_url:
            continue

        cond_raw = (row.get("state_of_vehicle") or row.get("condition") or "USED").strip().lower()
        condition = "new" if cond_raw == "new" else "used"

        year = row.get("year", "").strip()
        make = row.get("make", "").strip()
        trim = row.get("trim", "").strip()
        title_parts = [p for p in (year, make, model, trim) if p]
        vehicle_title = " ".join(title_parts) or row.get("title", "").strip()

        miles = re.sub(r"[^\d]", "", str(row.get("mileage.value", "0"))) or "0"
        body_style = row.get("body_style", "").strip().lower()
        drivetrain = row.get("drivetrain", "").strip().upper()
        joiner = "&" if "?" in vdp_url else "?"

        writer.writerow({
            "id": row.get("vehicle_id", vin).strip(),
            "vin": vin,
            "title": vehicle_title,
            "google_product_category": "916",
            "brand": make,
            "model": model,
            "year": year,
            "trim": trim,
            "condition": condition,
            "price": price,
            "mileage": f"{miles} miles",
            "color": row.get("exterior_color", "").strip(),
            "body_style": body_style if body_style in ALLOWED_BODY_STYLES else "",
            "drivetrain": drivetrain if drivetrain in ALLOWED_DRIVETRAINS else "",
            "image_link": image_url,
            "vehicle_fulfillment(option:store_code)": f"in_store:{STORE_CODE}",
            "link_template": f"{vdp_url}{joiner}store={{store_code}}",
            "description": clean_description(row.get("description"), vehicle_title)
        })
        exported_count += 1

with open(os.path.join(OUTPUT_DIR, "index.html"), mode="w", encoding="utf-8") as idx:
    idx.write(f"<p>Huntsville Trucks feed active ({exported_count} vehicles).</p>")

print(f"Exported {exported_count} compliant vehicles.")
