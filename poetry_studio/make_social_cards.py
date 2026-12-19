import base64
import io
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
PROFILE = ROOT / "profile.json"

NAVY = (12, 24, 42)
PANEL = (19, 38, 63)
GOLD = (238, 195, 115)
WHITE = (255, 250, 239)
MUTED = (190, 204, 221)


def font(size, bold=False, text=""):
    if any("\u0980" <= character <= "\u09ff" for character in text):
        return ImageFont.truetype(str(ASSETS / "NotoSerifBengali.ttf"), size)
    candidates = [
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def wrap(draw, text, selected_font, width):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and draw.textbbox((0, 0), candidate, font=selected_font)[2] > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def instagram_icon(draw, x, y, size):
    color = (236, 97, 143)
    draw.rounded_rectangle((x, y, x + size, y + size), radius=size // 4, outline=color, width=max(3, size // 13))
    draw.ellipse((x + size // 4, y + size // 4, x + size * 3 // 4, y + size * 3 // 4), outline=color, width=max(3, size // 13))
    dot = size // 7
    draw.ellipse((x + size * 3 // 4, y + size // 5, x + size * 3 // 4 + dot, y + size // 5 + dot), fill=color)


def youtube_icon(draw, x, y, size):
    red = (238, 46, 59)
    draw.rounded_rectangle((x, y + size // 8, x + size, y + size * 7 // 8), radius=size // 4, fill=red)
    draw.polygon(
        [(x + size * 43 // 100, y + size * 32 // 100),
         (x + size * 43 // 100, y + size * 68 // 100),
         (x + size * 70 // 100, y + size // 2)],
        fill=WHITE,
    )


def facebook_icon(draw, x, y, size):
    blue = (73, 113, 190)
    draw.ellipse((x, y, x + size, y + size), fill=blue)
    selected_font = font(size * 4 // 5, bold=True)
    draw.text((x + size // 3, y - size // 20), "f", font=selected_font, fill=WHITE)


def circular_photo(image, photo, x, y, diameter):
    side = round(min(photo.size) * 0.78)
    left = max(0, min(photo.width - side, round(photo.width * 0.47 - side / 2)))
    top = max(0, min(photo.height - side, round(photo.height * 0.43 - side / 2)))
    crop = photo.crop((left, top, left + side, top + side))
    artwork = ImageOps.fit(crop, (diameter, diameter), method=Image.Resampling.LANCZOS)
    mask = Image.new("L", (diameter * 3, diameter * 3))
    ImageDraw.Draw(mask).ellipse((0, 0, diameter * 3 - 1, diameter * 3 - 1), fill=255)
    mask = mask.resize((diameter, diameter), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    draw.ellipse((x - 9, y - 9, x + diameter + 9, y + diameter + 9), fill=GOLD)
    image.paste(artwork, (x, y), mask)
    draw.ellipse((x - 15, y - 15, x + diameter + 15, y + diameter + 15),
                 outline=(88, 82, 68), width=2)


def background(size):
    image = Image.new("RGB", size, NAVY)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 24, size[0] - 25, size[1] - 25), radius=30,
                           outline=(51, 65, 83), width=2)
    draw.line((65, 47, min(size[0] - 65, 360), 47), fill=GOLD, width=3)
    return image


def draw_shaped_text(page, image, position, text, size, color, bold=False,
                     font_family="CardBengali"):
    page.locator("#text").evaluate(
        """(element, value) => {
            element.textContent = value.text;
            element.style.fontSize = `${value.size}px`;
            element.style.fontWeight = value.bold ? "700" : "400";
            element.style.fontFamily = value.fontFamily;
            element.style.color = value.color;
        }""",
        {"text": text, "size": size, "bold": bold, "fontFamily": font_family,
         "color": f"rgb{color}"},
    )
    page.evaluate("() => document.fonts.ready.then(() => true)")
    bounds = page.locator("#text").bounding_box()
    if not bounds:
        raise ValueError(f"Could not measure Bengali social-card text: {text!r}")
    viewport = Image.open(io.BytesIO(page.screenshot(omit_background=True))).convert("RGBA")
    layer = viewport.crop((0, 0, math.ceil(bounds["width"]), math.ceil(bounds["height"])))
    image.paste(layer, position, layer)


def account_rows(page, draw, profile, image, x, y, row_height, icon_size, text_size):
    accounts = profile["social"]["accounts"]
    entries = [
        ("instagram", "Instagram", f"{accounts['instagram']['display_name']} · @{accounts['instagram']['id']}", instagram_icon),
        ("youtube", "YouTube", f"{accounts['youtube']['display_name']} · @{accounts['youtube']['id']}", youtube_icon),
        ("facebook", "Facebook", accounts["facebook"]["display_name"], facebook_icon),
    ]
    for _, label, identity, icon_fn in entries:
        icon_fn(draw, x, y + (row_height - icon_size) // 2, icon_size)
        draw.text((x + icon_size + 18, y + 3), label, font=font(text_size, bold=True), fill=GOLD)
        draw_shaped_text(page, image, (x + icon_size + 18, y + text_size + 7),
                         identity, text_size - 2, WHITE,
                         font_family="Arial, CardBengali, sans-serif")
        y += row_height
    return y


def draw_landscape(page, photo, profile):
    width, height = 1280, 720
    image = background((width, height))
    draw = ImageDraw.Draw(image)
    circular_photo(image, photo, 70, 172, 320)
    left = 452
    draw.text((left, 53), "THANK YOU FOR WATCHING", font=font(23, bold=True), fill=GOLD)
    name = profile["social"]["display_name"].split(" / ", 1)
    draw_shaped_text(page, image, (left, 83), name[0], 61, GOLD, bold=True,
                     font_family="CardEnglish")
    draw_shaped_text(page, image, (left, 153), name[1], 48, GOLD,
                     font_family="CardGalada")
    draw_shaped_text(page, image, (left, 211), "Beautiful poems & stories", 30, MUTED,
                     font_family="CardEnglish")
    draw.rounded_rectangle((left, 254, 1207, 297), radius=12, fill=PANEL)
    draw.text((left + 18, 262), "LIKE  •  COMMENT  •  SHARE  •  SUBSCRIBE",
              font=font(23, bold=True), fill=GOLD)

    script = profile["closing"]["social_cta"]["youtube"]
    lines = wrap(draw, script, font(23), 746)
    y = 319
    for line in lines:
        draw.text((left, y), line, font=font(23), fill=WHITE)
        y += 33
    if y > 459:
        raise ValueError("Landscape CTA script overflows the social-account area.")

    draw.line((left, 461, 1207, 461), fill=(68, 87, 111), width=2)
    account_rows(page, draw, profile, image, left, 477, 65, 38, 21)
    return image


def draw_portrait(page, photo, profile, youtube=False):
    width, height = 1080, 1920
    image = background((width, height))
    draw = ImageDraw.Draw(image)
    left = 72
    draw.text((left, 94), "THANK YOU FOR WATCHING", font=font(31, bold=True), fill=GOLD)
    circular_photo(image, photo, 690, 184, 270)
    name = profile["social"]["display_name"].split(" / ", 1)
    draw_shaped_text(page, image, (left, 194), name[0], 78, GOLD, bold=True,
                     font_family="CardEnglish")
    if len(name) > 1:
        draw_shaped_text(page, image, (left, 292), name[1], 72, GOLD,
                         font_family="CardGalada")
    draw_shaped_text(page, image, (left, 490), "Beautiful poems & stories", 42, MUTED,
                     font_family="CardEnglish")
    draw.line((left, 554, 1008, 554), fill=(68, 87, 111), width=2)
    draw.rounded_rectangle((left, 598, 1008, 682), radius=18, fill=PANEL)
    heading = "SUBSCRIBE ON YOUTUBE" if youtube else "FOLLOW ON INSTAGRAM & FACEBOOK"
    draw.text((left + 24, 622), heading, font=font(32, bold=True), fill=GOLD)

    script = profile["closing"]["social_cta"]["youtube" if youtube else "instagram_facebook"]
    lines = wrap(draw, script, font(36), 930)
    y = 734
    for line in lines:
        draw.text((left, y), line, font=font(36), fill=WHITE)
        y += 54
    if y > 1190:
        raise ValueError("Portrait CTA script overflows the social-account area.")

    divider_y = 1200
    draw.line((left, divider_y, 1008, divider_y), fill=(68, 87, 111), width=2)
    account_rows(page, draw, profile, image, left, divider_y + 32, 132, 58, 31)
    return image


def main():
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    source = ROOT / profile["closing"]["social_cta"]["image"]
    signature = profile["closing"]["signature_fonts"]
    fonts = {
        "CardBengali": ROOT / profile["font"]["file"],
        "CardGalada": ROOT / signature["bengali"]["file"],
        "CardEnglish": ROOT / signature["english"]["file"],
    }
    encoded_fonts = {
        family: base64.b64encode(path.read_bytes()).decode("ascii")
        for family, path in fonts.items()
    }
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1800, "height": 220})
            css_fonts = (
                f"@font-face{{font-family:CardBengali;src:url(data:font/ttf;base64,{encoded_fonts['CardBengali']})}}"
                f"@font-face{{font-family:CardGalada;src:url(data:font/ttf;base64,{encoded_fonts['CardGalada']})}}"
                f"@font-face{{font-family:CardEnglish;src:url(data:font/ttf;base64,{encoded_fonts['CardEnglish']});font-weight:400 700}}"
            )
            page.set_content(f"<style>{css_fonts}html,body{{margin:0;padding:0;background:transparent}}"
                             "#text{display:inline-block;font-family:CardBengali;font-size:48px;"
                             "line-height:1.35;white-space:pre}</style><span id='text'></span>")
            page.evaluate("() => document.fonts.ready.then(() => true)")
            with Image.open(source) as opened:
                photo = opened.convert("RGB")
                youtube = draw_landscape(page, photo, profile)
                reels = draw_portrait(page, photo, profile)
                youtube_short = draw_portrait(page, photo, profile, youtube=True)
        finally:
            browser.close()
    youtube.save(ASSETS / "youtube_end_card.png", optimize=True)
    reels.save(ASSETS / "reels_end_card.png", optimize=True)
    youtube_short.save(ROOT / profile["platforms"]["youtube"]["portrait_end_card"], optimize=True)
    print("Created circular-photo YouTube, Reels, and portrait YouTube Subscribe cards.")


if __name__ == "__main__":
    main()
