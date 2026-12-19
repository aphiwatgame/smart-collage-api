from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from typing import List, Optional
from PIL import Image, ImageDraw, ImageFont, ImageOps
import requests
import io

app = FastAPI(title="Smart Collage API - Justified Pro")

class CollageRequest(BaseModel):
    image_urls: List[str]
    watermark: Optional[str] = ""
    page_tag: Optional[str] = ""

def download_image(url: str) -> Optional[Image.Image]:
    try:
        res = requests.get(url, timeout=15)
        if res.status_code == 200:
            img = Image.open(io.BytesIO(res.content))
            img = ImageOps.exif_transpose(img)
            return img.convert("RGB")
    except Exception as e:
        print(f"Download error {url}: {e}")
    return None

def group_into_smart_rows(imgs: list):
    n = len(imgs)
    if n == 1:
        return [imgs]
    if n == 2:
        # ถ้าแนวตั้งทั้งคู่ -> วางซ้าย-ขวา เต็มแผ่นสวย
        if all(x["ratio"] < 0.95 for x in imgs):
            return [imgs]
        return [[imgs[0]], [imgs[1]]]

    portraits = [x for x in imgs if x["ratio"] < 0.95]
    landscapes = [x for x in imgs if x["ratio"] >= 0.95]

    rows = []
    # รูปแนวนอน: วางแถวละ 1-2 รูป
    i = 0
    while i < len(landscapes):
        if len(landscapes) - i == 1:
            rows.append([landscapes[i]])
            i += 1
        elif len(landscapes) - i >= 2 and n >= 5:
            rows.append(landscapes[i:i+2])
            i += 2
        else:
            rows.append([landscapes[i]])
            i += 1

    # รูปแนวตั้ง: วางแถวละ 2-3 รูป
    j = 0
    while j < len(portraits):
        rem = len(portraits) - j
        if rem == 4:
            rows.append(portraits[j:j+2])
            rows.append(portraits[j+2:j+4])
            j += 4
        elif rem >= 3 and n >= 6:
            rows.append(portraits[j:j+3])
            j += 3
        elif rem >= 2:
            rows.append(portraits[j:j+2])
            j += 2
        else:
            if rows:
                shortest_row = min(rows, key=lambda r: len(r))
                shortest_row.append(portraits[j])
            else:
                rows.append([portraits[j]])
            j += 1

    return rows

@app.get("/")
def health_check():
    return {"status": "ok", "service": "Smart Collage API - Justified Pro"}

@app.post("/collage")
def create_collage(req: CollageRequest):
    imgs = []
    for url in req.image_urls[:9]:
        im = download_image(url)
        if im:
            imgs.append({"img": im, "ratio": im.width / max(1, im.height)})

    if not imgs:
        raise HTTPException(status_code=400, detail="No valid images downloaded")

    canvas_w = 1200
    gap = 6
    rows = group_into_smart_rows(imgs)

    row_heights = []
    for row in rows:
        sum_ratios = sum(item["ratio"] for item in row)
        avail_w = canvas_w - gap * (len(row) + 1)
        row_h = int(avail_w / sum_ratios)
        row_h = max(220, min(row_h, 900))
        row_heights.append(row_h)

    total_h = sum(row_heights) + gap * (len(rows) + 1)
    canvas = Image.new("RGB", (canvas_w, total_h), (255, 255, 255))

    y_cursor = gap
    for row, row_h in zip(rows, row_heights):
        avail_w = canvas_w - gap * (len(row) + 1)
        sum_ratios = sum(item["ratio"] for item in row)
        x_cursor = gap

        for idx, item in enumerate(row):
            if idx == len(row) - 1:
                box_w = canvas_w - gap - x_cursor
            else:
                box_w = int((item["ratio"] / sum_ratios) * avail_w)

            tile = ImageOps.fit(item["img"], (max(1, box_w), max(1, row_h)), method=Image.Resampling.LANCZOS)
            canvas.paste(tile, (x_cursor, y_cursor))
            x_cursor += box_w + gap

        y_cursor += row_h + gap

    if req.watermark:
        text = f"{req.watermark} {req.page_tag}".strip()
        draw = ImageDraw.Draw(canvas, "RGBA")
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
        except Exception:
            font = ImageFont.load_default()

        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pad_x, pad_y = 24, 14
        rx2 = canvas_w - 22
        ry2 = total_h - 22
        rx1 = rx2 - tw - pad_x * 2
        ry1 = ry2 - th - pad_y * 2

        draw.rounded_rectangle([rx1, ry1, rx2, ry2], radius=14, fill=(0, 0, 0, 185), outline=(255, 255, 255, 220), width=3)
        draw.text((rx1 + pad_x, ry1 + pad_y - 4), text, font=font, fill=(255, 153, 0, 255))

    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=92)
    return Response(content=buf.getvalue(), media_type="image/jpeg")
