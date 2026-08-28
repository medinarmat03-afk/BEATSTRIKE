from PIL import Image
import os

os.chdir(r'C:\Users\Aj Medina\OneDrive\V1')
out = r'C:\Users\Aj Medina\OneDrive\V1\frame_debug'
os.makedirs(out, exist_ok=True)

COLS = 6
TARGET_H = 200
BG_COL = (60, 60, 60)

fnames = {
    'Mat':           'Mat idle.png',
    'Itadori':       'Itadori idle.png',
    'Dio':           'Dio idle.png',
    'Vox':           'Vox idle.png',
    'Fin_and_Jake':  'Fin and Jake idle.png',
    'Gojo':          'Gojo idle.png',
}


print(f"{'Char':<14} {'W':>5} {'H':>5} {'FW':>8}  content-widths per frame")
for name, fname in fnames.items():
    img = Image.open(fname).convert('RGBA')
    W, H = img.size
    fw = W / COLS
    cw = []
    for c in range(COLS):
        x0 = round(c * fw)
        x1 = round((c + 1) * fw)
        frame = img.crop((x0, 0, x1, H))
        bbox = frame.getbbox()
        cw.append(bbox[2] - bbox[0] if bbox else 0)
    print(f"{name:<14} {W:>5} {H:>5} {fw:>8.2f}  {cw}")

print()


for name, fname in fnames.items():
    img = Image.open(fname).convert('RGBA')
    W, H = img.size
    fw = W / COLS
    row_imgs = []
    for c in range(COLS):
        x0 = round(c * fw)
        x1 = round((c + 1) * fw)
        frame = img.crop((x0, 0, x1, H))
        scale = TARGET_H / H
        nw = max(1, round(frame.width * scale))
        frame = frame.resize((nw, TARGET_H), Image.LANCZOS)
        bg = Image.new('RGBA', (nw, TARGET_H), (60, 60, 60, 255))
        bg.paste(frame, (0, 0), frame)
        row_imgs.append(bg.convert('RGB'))

    total_w = sum(i.width for i in row_imgs)
    row = Image.new('RGB', (total_w, TARGET_H), (40, 40, 40))
    x = 0
    for fi in row_imgs:
        row.paste(fi, (x, 0))
        x += fi.width
    out_path = os.path.join(out, name + '_all_frames.png')
    row.save(out_path)
    print(f'Saved: {out_path}')