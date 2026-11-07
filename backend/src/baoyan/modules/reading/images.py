"""Bounded image decoding, PDFium rendering and public-XHS-only downloads."""
from io import BytesIO
import math,threading
from urllib.parse import urlsplit,urlunsplit,urljoin
from PIL import Image,ImageOps
import httpx2

MAX_PIXELS=24000000
PDF_LOCK=threading.Lock()
IMAGE_MIME={'JPEG':'image/jpeg','PNG':'image/png','WEBP':'image/webp','GIF':'image/gif'}


def image_info(data):
    with Image.open(BytesIO(data)) as image:
        if image.format not in IMAGE_MIME or image.width*image.height>MAX_PIXELS or max(image.size)>20000:raise ValueError('IMAGE_SIZE_OR_FORMAT')
        image.verify()
    with Image.open(BytesIO(data)) as image:return image.format,getattr(image,'n_frames',1),image.size


def decode(data,index=1):
    image_info(data)
    with Image.open(BytesIO(data)) as image:
        image.seek(index-1);return ImageOps.exif_transpose(image).convert('RGB').copy()


def pdf_page(data,index):
    import pypdfium2 as pdfium
    with PDF_LOCK:
        document=pdfium.PdfDocument(data)
        try:
            if len(document)>80 or index<1 or index>len(document):raise ValueError('PDF_PAGE_RANGE')
            page=document[index-1]
            try:
                width,height=page.get_size()
                if min(width,height)<=0:raise ValueError('PDF_GEOMETRY')
                scale=min(2,1800/max(width,height))
                bitmap=page.render(scale=scale)
                try:return bitmap.to_pil().convert('RGB').copy()
                finally:bitmap.close()
            finally:page.close()
        finally:document.close()


def encode(image,quality=90):
    output=BytesIO();image.save(output,format='JPEG',quality=quality);return output.getvalue()


def tiles(image):
    original=image.size;resized=False;owned=[]
    for _ in range(12):
        width,height=image.size
        tile_width=min(width,1400);tile_height=min(2000,max(800,int(1600000/tile_width)))
        count=math.ceil(width/tile_width)*math.ceil(height/tile_height)
        if width*height<=16000000 and count<=12:break
        image=image.resize((max(1,int(width*.88)),max(1,int(height*.88))),Image.Resampling.LANCZOS);owned.append(image);resized=True
    pieces=[]
    for y in range(0,image.height,tile_height):
        for x in range(0,image.width,tile_width):
            piece=image.crop((x,y,min(x+tile_width,image.width),min(y+tile_height,image.height)))
            try:pieces.append(encode(piece))
            finally:piece.close()
    preview=image.copy();preview.thumbnail((1600,1600))
    try:thumbnail=encode(preview,85)
    finally:preview.close()
    for resized_image in owned:resized_image.close()
    return pieces,thumbnail,original,resized


def xhs_url(value):
    try:
        parts=urlsplit(value);host=(parts.hostname or '').lower()
        if parts.scheme not in ('https','http') or parts.username or parts.password or parts.port not in (None,80,443):return None
        if not (host=='xhscdn.com' or host.endswith('.xhscdn.com')):return None
        return urlunsplit(('https',parts.netloc,parts.path,parts.query,''))
    except (TypeError,ValueError):return None


async def download(url):
    async with httpx2.AsyncClient(timeout=25,trust_env=False,follow_redirects=False) as client:
        for _ in range(4):
            url=xhs_url(url)
            if not url:raise ValueError('IMAGE_DOMAIN_UNSUPPORTED')
            async with client.stream('GET',url,headers={'Referer':'https://www.xiaohongshu.com/'}) as response:
                if response.status_code in (301,302,303,307,308):url=urljoin(url,response.headers.get('location',''));continue
                if response.status_code!=200:raise ValueError('IMAGE_DOWNLOAD_FAILED')
                data=bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data)>8*1024*1024:raise ValueError('IMAGE_TOO_LARGE')
                image_info(bytes(data));return bytes(data)
    raise ValueError('IMAGE_REDIRECT_LIMIT')
