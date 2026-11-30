import sys
from pathlib import Path
from PIL import Image, ImageDraw

source, output = map(Path, sys.argv[1:3])
paths = sorted(source.glob("slide*.png"))
if not paths:
    raise RuntimeError("スライド画像がありません")
width, height = 350, 263
cols = 3
sheet = Image.new("RGB", (cols*(width+12)+12, ((len(paths)+cols-1)//cols)*(height+26)+8), "white")
draw = ImageDraw.Draw(sheet)
for i, path in enumerate(paths):
    im = Image.open(path).convert("RGB")
    im.thumbnail((width,height))
    x, y = 8+(i%cols)*(width+12), 4+(i//cols)*(height+26)
    sheet.paste(im, (x, y+18))
    draw.text((x,y), path.stem, fill=(40,40,40))
sheet.save(output)
print(output)
