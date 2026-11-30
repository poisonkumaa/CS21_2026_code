"""Check rendered pages for clipped text and replayed previous slides for pixel drift."""
from pathlib import Path
from xml.etree import ElementTree as ET
import argparse
import re
import subprocess
import numpy as np
from PIL import Image

def parse_pairs(value):
    if not value:
        return []
    pairs = []
    for pair in value.split(","):
        source, final = pair.split("=")
        pairs.append((int(source),int(final)))
    return pairs

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('render_folder',type=Path)
    parser.add_argument('--pairs',default='',help='元ページ=新ページ（カンマ区切り）')
    parser.add_argument('--reference',type=Path,default=Path(__file__).parent/'oct27'/'pdf_png')
    args=parser.parse_args()
    pdf=args.render_folder/'render.pdf'
    xml=subprocess.run(['pdftotext','-bbox-layout','-enc','UTF-8',str(pdf),'-'],capture_output=True,check=True).stdout
    tree=ET.fromstring(xml[xml.index(b'<html'):])
    pages=tree.findall('.//{*}page')
    warnings=[]
    for idx,p in enumerate(pages,1):
        words=[]
        for node in p.findall('.//{*}word'):
            text=''.join(node.itertext()).strip()
            x,y,r,b=map(float,[node.get(v) for v in ('xMin','yMin','xMax','yMax')])
            if x<-.5 or y<-.5 or r>float(p.get('width'))+.5 or b>float(p.get('height'))+.5:
                warnings.append((idx,text,(x,y,r,b)))
            words.append(text)
        print(f'{idx:02d}  {len(words):3d} テキスト断片  {" ".join(words)[:72]}')
    print('ページ外のテキスト',warnings)
    if args.pairs:
        dest=args.render_folder/'same-scale'
        dest.mkdir(exist_ok=False)
        subprocess.run(['pdftoppm','-r','95','-png',str(pdf),str(dest/'slide')],check=True)
        for old,new in parse_pairs(args.pairs):
            a=np.asarray(Image.open(args.reference/f'slide-{old:02d}.png').convert('RGB'),dtype=np.int16)
            b=np.asarray(Image.open(dest/f'slide-{new:02d}.png').convert('RGB'),dtype=np.int16)
            # The upper right corner displays the new page number.
            err=np.abs(a-b)
            err[:int(a.shape[0]*.12),int(a.shape[1]*.87):]=0
            print(f'元{old}・新{new} 差分画素率（右上ページ番号外、RGB差>8） {(err.max(2)>8).mean()*100:.4f}%')
    if warnings:
        raise SystemExit(2)

if __name__=='__main__':
    main()
