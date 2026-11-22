"""CC0-1.0. Render the original fictional interviewer's idle frame and speaking loop.
Usage: FFMPEG=/path/to/ffmpeg python scripts/render_interviewer.py (requires Pillow).
"""
import math
import os
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / 'frontend/src/modules/interview/media'
SIZE = (720, 450)


def frame(t, talking=True):
    im = Image.new('RGB', SIZE, '#c2cfbd')
    d = ImageDraw.Draw(im)
    # Afternoon light on a study wall and a shelf of books.
    d.polygon([(0, 0), (342, 0), (128, 310), (0, 326)], fill='#e9e5ce')
    d.rectangle((44, 54, 182, 163), fill='#a89477')
    d.rectangle((50, 60, 176, 157), fill='#e8e2cf')
    d.ellipse((109, 77, 134, 102), fill='#d9b175')
    d.polygon([(60, 145), (100, 95), (122, 121), (143, 104), (167, 145)], fill='#8b9c88')
    d.rectangle((502, 137, 688, 146), fill='#958469')
    for i,(h,c) in enumerate([(55,'#73807c'),(66,'#b89f82'),(51,'#d9c6a6'),(62,'#6b837b'),(57,'#b3856e')]):
        x=517+18*i
        d.rectangle((x,137-h,x+14,136),fill=c)
        d.line((x+2,130,x+12,130),fill='#eadfca',width=2)
    d.rounded_rectangle((620,111,652,137),radius=6,fill='#be9b7d')
    for bx,by in [(604,78),(629,68),(639,63),(652,77)]:
        d.ellipse((bx,by,bx+12,by+31),fill='#697d67')
        d.line((bx+6,by+20,637,115),fill='#697d67',width=3)
    # Jacket, neck and open collar.
    d.ellipse((178,338,541,572),fill='#364e49')
    d.polygon([(285,350),(328,328),(388,328),(435,352),(383,450),(339,450)], fill='#e9e4d5')
    d.polygon([(326,286),(391,286),(391,343),(360,370),(326,340)], fill='#cc997d')
    d.polygon([(326,325),(360,369),(338,384),(309,346)], fill='#faf5e8')
    d.polygon([(391,325),(360,369),(382,384),(408,346)], fill='#f5efdf')
    for side in [-1,1]:
        d.polygon([(360+side*47,336),(360+side*82,350),(360+side*101,388),
                   (360+side*76,392),(360+side*85,405),(360+side*40,450)],fill='#476158')
    # Face and hair, with subtle blink and animated mouth.
    skin='#e2b59a'
    d.ellipse((265,181,300,244),fill=skin); d.ellipse((421,181,455,244),fill=skin)
    d.rounded_rectangle((283,85,437,313),radius=69,fill=skin)
    d.polygon([(281,181),(277,132),(290,101),(312,76),(363,65),(395,69),
               (417,86),(437,99),(444,127),(435,179),(422,153),(415,119),
               (387,112),(362,117),(330,114),(305,126),(293,170)],fill='#474640')
    d.arc((282,73,406,152),190,306,fill='#72716a',width=5)
    for x in [323,397]:
        d.arc((x-20,174,x+18,194),196,330,fill='#67594a',width=4)
        if 2.1 < t < 2.25: d.line((x-8,201,x+8,201),fill='#4e483e',width=3)
        else:
            d.ellipse((x-4,196,x+4,205),fill='#443d36')
        d.rounded_rectangle((x-31,186,x+30,217),radius=11,outline='#474f48',width=4)
    d.line((353,194,367,194),fill='#474f48',width=4)
    d.line((356,207,349,236,361,238),fill='#bf8d72',width=3)
    mouth = 2+round((1+math.sin(12*math.pi*t/3)*math.cos(4*math.pi*t/3))*6) if talking else 1
    d.ellipse((339,260-mouth//3,380,262+mouth),fill='#83574b')
    if mouth>6: d.rounded_rectangle((344,260,375,263),radius=2,fill='#f6e5d2')
    return im


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    frame(0,False).save(OUT/'teacher-idle.webp', quality=93)
    with subprocess.Popen([os.environ.get('FFMPEG','ffmpeg'),'-y','-loglevel','error','-f','rawvideo',
            '-pix_fmt','rgb24','-s','720x450','-r','24','-i','-','-an','-c:v','libx264',
            '-pix_fmt','yuv420p','-movflags','+faststart',str(OUT/'teacher-speaking.mp4')],stdin=subprocess.PIPE) as encoder:
        for i in range(72): encoder.stdin.write(frame(i/24).tobytes())
        encoder.stdin.close()
        if encoder.wait(): raise RuntimeError('video encoding failed')
