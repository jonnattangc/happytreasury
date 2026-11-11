"""Parsers de cartolas bancarias. Cada parser recibe el texto del PDF y entrega movimientos.

Para agregar un banco específico: crear un módulo con una función
`extraer(texto: str) -> list[Movimiento]` y registrarla en PARSERS.
"""
import html
import io
import logging
import re

from pypdf import PdfReader

from parsers import generico
from parsers.modelo import Movimiento

PARSERS = {
    'generico': generico.extraer,
}


# Algunos PDF traen entidades HTML en los nombres, a veces con los delimitadores perdidos:
# "Mar&iacute;a" o "Mar?iacute?a" -> "María".
_ENTIDAD = re.compile(r'[&?]([A-Za-z]{2,8}|#\d{2,5});?\??')


def reparar_entidades(texto: str) -> str:
    def reemplazar(coincidencia: re.Match) -> str:
        nombre = coincidencia.group(1)
        decodificado = html.unescape(f'&{nombre};')
        return decodificado if decodificado != f'&{nombre};' else coincidencia.group(0)
    return _ENTIDAD.sub(reemplazar, texto)


def texto_pdf(contenido: bytes) -> str:
    lector = PdfReader(io.BytesIO(contenido))
    if lector.is_encrypted:
        raise ValueError('La cartola está protegida con contraseña')
    paginas = []
    for pagina in lector.pages:
        try:
            paginas.append(pagina.extract_text(extraction_mode='layout') or '')
        except Exception:
            logging.warning('Modo layout no disponible para una página; se usa extracción simple')
            paginas.append(pagina.extract_text() or '')
    return reparar_entidades('\n'.join(paginas))


def extraer_movimientos(contenido: bytes, parser: str = 'generico') -> list[Movimiento]:
    texto = texto_pdf(contenido)
    if not texto.strip():
        raise ValueError('La cartola no tiene texto extraíble (¿PDF escaneado?)')
    return PARSERS[parser](texto)
