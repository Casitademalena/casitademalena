"""Procesamiento de imágenes subidas: se validan, se normalizan y se guardan en la base de datos."""
import warnings
from io import BytesIO

from django import forms
from PIL import Image, ImageChops, ImageOps

MAX_BYTES = 8 * 1024 * 1024
# Una foto de celular moderna tiene ~12-50 MP. Más que eso suele ser un archivo malicioso
# ("bomba" de píxeles: pesa poco pero al abrirlo ocupa gigas de memoria).
MAX_PIXELES = 60_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELES
warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)  # se rechaza abajo con un mensaje claro
FORMATOS = {"JPEG", "PNG", "WEBP", "GIF", "BMP", "MPO"}


def validar_imagen(archivo):
    """Para los formularios: rechaza archivos muy pesados, con demasiados píxeles o que no son imágenes."""
    if not archivo:
        return archivo
    if archivo.size > MAX_BYTES:
        raise forms.ValidationError("La imagen pesa más de 8 MB. Usa una más liviana.")
    try:
        archivo.seek(0)
        with Image.open(archivo) as img:
            ancho, alto = img.size
            formato = img.format
    except Exception:  # noqa: BLE001 — cualquier archivo raro es inválido
        raise forms.ValidationError("El archivo no es una imagen válida (usa JPG o PNG).")
    finally:
        archivo.seek(0)
    if formato not in FORMATOS:
        raise forms.ValidationError("Formato de imagen no permitido. Usa JPG o PNG.")
    if ancho * alto > MAX_PIXELES:
        raise forms.ValidationError("La imagen es demasiado grande (más de 60 megapíxeles). Redúcela e inténtalo de nuevo.")
    return archivo


def _abrir(archivo):
    archivo.seek(0)
    img = Image.open(archivo)
    img.draft("RGB", (2400, 2400))  # JPEG: decodifica directamente a tamaño reducido (rápido y con poca memoria)
    return ImageOps.exif_transpose(img)


def procesar_foto(archivo, lado=400):
    """Foto de estudiante: cuadrada, 400x400, JPEG liviano (se enfoca un poco hacia arriba, donde suele estar el rostro)."""
    img = _abrir(archivo).convert("RGB")
    img = ImageOps.fit(img, (lado, lado), method=Image.LANCZOS, centering=(0.5, 0.3))
    salida = BytesIO()
    img.save(salida, "JPEG", quality=85, optimize=True)
    return salida.getvalue()


def procesar_logo(archivo):
    """Logo: PNG con transparencia, máximo 800x320, conservando proporción."""
    img = _abrir(archivo).convert("RGBA")
    img.thumbnail((800, 320), Image.LANCZOS)
    salida = BytesIO()
    img.save(salida, "PNG", optimize=True)
    return salida.getvalue()


def icono_cuadrado(logo_png, lado, formato="PNG"):
    """Ícono para favoritos y pantalla de inicio: el logo centrado en un cuadrado blanco.

    Los celulares recortan o redondean las esquinas, así que se deja un margen alrededor."""
    with Image.open(BytesIO(logo_png)) as original:
        logo = original.convert("RGBA")
    caja = logo.getbbox()  # quita bordes transparentes sobrantes
    if caja:
        logo = logo.crop(caja)
    margen = 0.08 if lado <= 48 else 0.12  # en los íconos pequeños cada píxel cuenta
    util = max(1, round(lado * (1 - 2 * margen)))
    logo.thumbnail((util, util), Image.LANCZOS)
    if logo.width < util and logo.height < util:  # logo pequeño: se agranda hasta llenar el espacio
        escala = util / max(logo.size)
        logo = logo.resize((max(1, round(logo.width * escala)), max(1, round(logo.height * escala))), Image.LANCZOS)
    fondo = Image.new("RGBA", (lado, lado), (255, 255, 255, 255))
    fondo.alpha_composite(logo, ((lado - logo.width) // 2, (lado - logo.height) // 2))
    salida = BytesIO()
    if formato == "ICO":
        fondo.save(salida, "ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    else:
        fondo.convert("RGB").save(salida, "PNG", optimize=True)
    return salida.getvalue()


def procesar_firma(archivo):
    """Firma escaneada o fotografiada: fondo blanco → transparente, recortada y de máximo 600x200."""
    img = _abrir(archivo).convert("RGBA")
    img.thumbnail((1800, 600), Image.LANCZOS)  # primero se reduce: el resto del trabajo es liviano
    r, g, b, a = img.split()
    claro = [canal.point(lambda v: 255 if v > 215 else 0) for canal in (r, g, b)]
    blanco = ImageChops.multiply(ImageChops.multiply(claro[0], claro[1]), claro[2])  # 255 donde los 3 canales son claros
    img.putalpha(ImageChops.subtract(a, blanco))
    caja = img.getbbox()
    if caja:
        img = img.crop(caja)
    img.thumbnail((600, 200), Image.LANCZOS)
    salida = BytesIO()
    img.save(salida, "PNG", optimize=True)
    return salida.getvalue()
