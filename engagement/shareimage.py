"""Image d'aperçu (1200 x 630) d'un résultat : celle que WhatsApp affiche quand on partage le lien."""
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.themes import DEFAULTS

W, H = 1200, 630


FONT_DIR = Path(__file__).resolve().parent / 'fonts'   # Plus Jakarta Sans (licence OFL), avec les accents


def _font(size, weight='800'):
    try:
        return ImageFont.truetype(str(FONT_DIR / f'PlusJakartaSans-{weight}.ttf'), size)
    except OSError:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()


def _fit(draw, text, font, width):
    while text and draw.textlength(text, font=font) > width:
        text = text[:-2].rstrip() + '…' if not text.endswith('…') else text[:-2] + '…'
    return text


def render_png(name, title, percent, delta=None, tagline='DECEL · Tes cours, tes TD, tes examens corrigés'):
    c = DEFAULTS['dark']
    img = Image.new('RGB', (W, H), c['bg'])
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((40, 40, W - 40, H - 40), radius=36, fill=c['surface'], outline=c['border'], width=3)
    cx, cy, r = 300, 315, 170
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=c['surface-2'], width=34)
    pct = max(0, min(100, int(percent)))
    if pct:
        d.arc((cx - r, cy - r, cx + r, cy + r), start=-90, end=-90 + 360 * pct / 100, fill=c['accent'], width=34)
    big = _font(84)
    label = f'{pct} %'
    d.text((cx, cy), label, font=big, fill=c['text'], anchor='mm')
    x = 560
    d.text((x, 150), _fit(d, f'{name} a eu', _font(46, '700'), W - x - 90), font=_font(46, '700'), fill=c['text-secondary'])
    tf = _font(50)
    lines, line = [], ''
    for word in title.split():
        trial = (line + ' ' + word).strip()
        if d.textlength(trial, font=tf) <= W - x - 90:
            line = trial
        else:
            lines.append(line)
            line = word
    lines.append(line)
    lines = [l for l in lines if l][:2]
    if len(lines) == 2 and d.textlength(lines[1], font=tf) > W - x - 90:
        lines[1] = _fit(d, lines[1], tf, W - x - 90)
    for i, l in enumerate(lines):
        d.text((x, 212 + i * 62), _fit(d, l, tf, W - x - 90), font=tf, fill=c['text'])
    if delta is not None and delta > 0:
        d.rounded_rectangle((x, 350, x + 400, 420), radius=35, fill=c['kind-correction'])
        d.text((x + 200, 385), f'+{delta} points', font=_font(42), fill='#06122E', anchor='mm')
    d.text((x, 455), _fit(d, 'Essaie toi aussi sur DECEL', _font(38, '700'), W - x - 90), font=_font(38, '700'), fill=c['accent'])
    d.text((W // 2, H - 84), tagline, font=_font(30, '700'), fill=c['text-muted'], anchor='mm')
    out = BytesIO()
    img.save(out, 'PNG', optimize=True)
    return out.getvalue()
