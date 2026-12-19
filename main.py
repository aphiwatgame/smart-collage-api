from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from typing import List, Optional
from PIL import Image, ImageDraw, ImageFont, ImageOps
import requests
import io
import math

app = FastAPI(title="Smart Collage API")

class CollageRequest(BaseModel):
    image_urls: List[str]
    watermark: Optional[str] = ""
    page_tag: Optional[str] = ""

def download_image(url: str) -> Optional[Image.Image]:
    try:
        res = requests.get(url, timeout=15)
        if res.status_code == 200:
            img = Image.open(io.BytesIO(res.content))
            img = ImageOps.exif_transpose(img)  # แก้รูปหมุนตะแคงจากมือถืออัตโนมัติ
            return img.convert("RGB")
    except Exception as e:
        print(f"Download error {url}: {e}")
    return None

def get_layout_slots(count: int, is_landscape_canvas: bool):
    # พิกัดเป็นสัดส่วน 0-1000 (x, y, w, h, orient)
    if is_landscape_canvas:
        layouts = {
            1: [(0, 0, 1000, 1000)],
            2: [(0, 0, 1000, 500), (0, 500, 1000, 500)],
            3: [(0, 0, 1000, 550), (0, 550, 500, 450), (500, 550, 500, 450)],
            4: [(0, 0, 500, 500), (500, 0, 500, 500), (0, 500, 500, 500), (500, 500, 500, 500)],
            5: [(0, 0, 500, 500), (500, 0, 500, 500), (0, 500, 333, 500), (333, 500, 334, 500), (667, 500, 333, 500)],
            6: [(0, 0, 333, 500), (333, 0, 334, 500), (667, 0, 333, 500), (0, 500, 333, 500), (333, 500, 334, 500), (667, 500, 333, 500)],
            7: [(0, 0, 667, 380), (667, 0, 333, 380), (0, 380, 500, 310), (500, 380, 500, 310), (0, 690, 333, 310), (333, 690, 334, 310), (667, 690, 333, 310)],
            8: [(0, 0, 667, 400), (667, 0, 333, 400), (0, 400, 333, 300), (333, 400, 334, 300), (667, 400, 333, 300), (0, 700, 333, 300), (333, 700, 334, 300), (667, 700, 333, 300)],
            9: [(0, 0, 333, 333), (333, 0, 334, 333), (667, 0, 333, 333), (0, 333, 333, 334), (333, 333, 334, 334), (667, 333, 333, 334), (0, 667, 333, 333), (333, 667, 334, 333), (667, 667, 333, 333)],
        }
    else:
        # ค่าเริ่มต้น: แนวตั้ง 3:4 หรือ จัตุรัส 1:1
        layouts = {
            1: [(0, 0, 1000, 1000)],
            2: [(0, 0, 1000, 500), (0, 500, 1000, 500)],
            3: [(0, 0, 580, 1000), (580, 0, 420, 500), (580, 500, 420, 500)],
            4: [(0, 0, 500, 500), (500, 0, 500, 500), (0, 500, 500, 500), (500, 500, 500, 500)],
            5: [(0, 0, 500, 520), (500, 0, 500, 520), (0, 520, 333, 480), (333, 520, 334, 480), (667, 520, 333, 480)],
            6: [(0, 0, 500, 333), (500, 0, 500, 333), (0, 333, 500, 334), (500, 333, 500, 334), (0, 667, 500, 333), (500, 667, 500, 333)],
            7: [(0, 0, 667, 400), (667, 0, 333, 400), (0, 400, 500, 300), (500, 400, 500, 300), (0, 700, 333, 300), (333, 700, 334, 300), (667, 700, 333, 300)],
            8: [(0, 0, 667, 440), (667, 0, 333, 440), (0, 440, 333, 280), (333, 440, 334, 280), (667, 440, 333, 280), (0, 720, 333, 280), (333, 720, 334, 280), (667, 720, 333, 280)],
            9: [(0, 0, 333, 333), (333, 0, 334, 333), (667, 0, 333, 333), (0, 333, 333, 334), (333, 333, 334, 334), (667, 333, 333, 334), (0, 667, 333, 333), (333, 667, 334, 333), (667, 667, 333, 333)],
        }
    return layouts.get(min(count, 9), layouts[9])

def fit_or_crop_image(img: Image.Image, box_w: int, box_h: int) -> Image.Image:
    orig_w, orig_h = img.size
    img_ratio = orig_w / orig_h
    box_ratio = box_w / box_h
    ratio_diff = max(img_ratio / box_ratio, box_ratio / img_ratio)
    cover_loss = 1.0 - (1.0 / ratio_diff)

    if cover_loss <= 0.30:
        # ตัดขอบไม่เกิน 30% -> เต็มช่องสวยไม่มีขอบขาว
        return ImageOps.fit(img, (box_w, box_h), method=Image.Resampling.LANCZOS)
    else:
        # สัดส่วนต่างกันมาก -> ย่อพอดีกรอบ (Contain) ไม่ตัดรายละเอียดการทำงานทิ้ง
        bg = Image.new("RGB", (box_w, box_h), (242, 244, 247))
        thumb = img.copy()
        thumb.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
        offset_x = (box_w - thumb.width) // 2
        offset_y = (box_h - thumb.height) // 2
        bg.paste(thumb, (offset_x, offset_y))
        return bg

@app.get("/")
def health_check():
    return {"status": "ok", "service": "Smart Collage API"}

@app.post("/collage")
def create_collage(req: CollageRequest):
    imgs = []
    for url in req.image_urls[:9]:
        im = download_image(url)
        if im:
            imgs.append({"img": im, "ratio": im.width / im.height, "used": False})

    if not imgs:
        raise HTTPException(status_code=400, detail="No valid images downloaded")

    # นับสัดส่วนภาพเพื่อเลือก Canvas (3:4 แนวตั้ง / 4:3 แนวนอน / 1:1 จัตุรัส)
    count_l = sum(1 for x in imgs if x["ratio"] > 1.08)
    count_p = sum(1 for x in imgs if x["ratio"] < 0.92)
    total = len(imgs)

    if total == 1:
        r = imgs[0]["ratio"]
        if r > 1.0:
            canvas_w, canvas_h, is_land = 1200, int(1200 / r), True
        else:
            canvas_h, canvas_w, is_land = 1600, int(1600 * r), False
    elif count_l / total >= 0.75:
        canvas_w, canvas_h, is_land = 1600, 1200, True   # 4:3 แนวนอน
    elif count_p == 0 and count_l == 0:
        canvas_w, canvas_h, is_land = 1200, 1200, False  # 1:1 จัตุรัส
    else:
        canvas_w, canvas_h, is_land = 1200, 1600, False  # 3:4 แนวตั้ง (ค่าเริ่มต้น)

    canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
    gap = 6
    slots = get_layout_slots(total, is_land)

    for (sx, sy, sw, sh) in slots:
        box_x = int((sx / 1000.0) * (canvas_w - gap)) + gap
        box_y = int((sy / 1000.0) * (canvas_h - gap)) + gap
        box_w = int((sw / 1000.0) * (canvas_w - gap)) - gap
        box_h = int((sh / 1000.0) * (canvas_h - gap)) - gap
        box_ratio = box_w / max(1, box_h)

        # จับคู่รูปที่ยังไม่ใช้และสัดส่วนใกล้เคียงกับช่องที่สุด
        best_item = None
        best_diff = float("inf")
        for item in imgs:
            if item["used"]:
                continue
            diff = max(item["ratio"] / box_ratio, box_ratio / item["ratio"])
            if diff < best_diff:
                best_diff = diff
                best_item = item

        if not best_item:
            continue
        best_item["used"] = True

        tile = fit_or_crop_image(best_item["img"], box_w, box_h)
        canvas.paste(tile, (box_x, box_y))

    # วาดลายน้ำมุมขวาล่าง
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
        rx2 = canvas_w - 24
        ry2 = canvas_h - 24
        rx1 = rx2 - tw - pad_x * 2
        ry1 = ry2 - th - pad_y * 2

        draw.rounded_rectangle([rx1, ry1, rx2, ry2], radius=14, fill=(0, 0, 0, 185), outline=(255, 255, 255, 220), width=3)
        draw.text((rx1 + pad_x, ry1 + pad_y - 4), text, font=font, fill=(255, 153, 0, 255))

    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=90)
    return Response(content=buf.getvalue(), media_type="image/jpeg") 
