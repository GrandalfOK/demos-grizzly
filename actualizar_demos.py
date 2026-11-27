"""Genera feed.xml con las demos que aparecen en Videojuegos Argentinos."""
import html
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import formatdate

PAGINA = "https://videojuegosargentinos.com.ar/"
SECCION = "Demos para jugar ahora"
AGENTE = "LaCuevaDelGrizzly-Demos/1.0 (feed para una comunidad de Discord)"
FEED = "feed.xml"
VISTOS = "vistos.json"


def descargar(url):
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(pedido, timeout=30) as respuesta:
        return respuesta.read().decode("utf-8", errors="replace")


def ids_de_demos(pagina):
    """Devuelve los ID de juego que estan dentro de la seccion de demos."""
    titulos = list(re.finditer(r"<h([1-6])\b[^>]*>(.*?)</h\1\s*>", pagina, re.S | re.I))
    for i, titulo in enumerate(titulos):
        texto = html.unescape(re.sub(r"<[^>]+>|<!--.*?-->", " ", titulo.group(2), flags=re.S))
        if SECCION.lower() not in " ".join(texto.split()).lower():
            continue
        nivel = int(titulo.group(1))
        fin = next((t.start() for t in titulos[i + 1:] if int(t.group(1)) <= nivel), len(pagina))
        bloque = pagina[titulo.end():fin]
        ids = list(dict.fromkeys(re.findall(r"/juego/(\d+)", bloque)))
        if not ids:
            sys.exit("ERROR: encontre la seccion de demos pero no tiene juegos. No cambio nada.")
        if len(ids) > 30:
            sys.exit(f"ERROR: la seccion trae {len(ids)} juegos, parece mal recortada. No cambio nada.")
        return ids
    sys.exit(f"ERROR: no encontre la seccion '{SECCION}'. No cambio nada.")


def datos_de_steam(app_id):
    url = f"https://store.steampowered.com/api/appdetails?appids={app_id}&l=spanish"
    try:
        info = json.loads(descargar(url))[app_id]
        if not info["success"]:
            return None
        datos = info["data"]
        estudio = ", ".join(datos.get("developers", []))
        resumen = html.unescape(datos.get("short_description", ""))
        if estudio:
            resumen = f"{resumen} Estudio: {estudio}."
        return datos["name"], resumen.strip()
    except Exception as error:
        print(f"Aviso: no pude leer el juego {app_id} en Steam ({error}). Se reintenta despues.")
        return None


def main():
    ids = ids_de_demos(descargar(PAGINA))
    vistos = []
    if os.path.exists(VISTOS):
        with open(VISTOS, encoding="utf-8") as archivo:
            vistos = json.load(archivo)
    nuevos = [i for i in ids if i not in vistos]
    print(f"Demos en la pagina: {len(ids)}. Nuevas: {len(nuevos)}.")
    if not nuevos and os.path.exists(FEED):
        return

    anteriores = ET.parse(FEED).getroot().findall("channel/item") if os.path.exists(FEED) else []
    raiz = ET.Element("rss", version="2.0")
    canal = ET.SubElement(raiz, "channel")
    ET.SubElement(canal, "title").text = "La Cueva del Grizzly - Demos argentinas"
    ET.SubElement(canal, "link").text = PAGINA
    ET.SubElement(canal, "description").text = "Demos de juegos argentinos. Fuente: Videojuegos Argentinos."

    agregados = []
    for app_id in nuevos:
        datos = datos_de_steam(app_id)
        time.sleep(1)
        if datos is None:
            continue
        item = ET.Element("item")
        ET.SubElement(item, "title").text = f"Demo argentina: {datos[0]}"
        ET.SubElement(item, "link").text = f"https://store.steampowered.com/app/{app_id}/"
        ET.SubElement(item, "guid", isPermaLink="false").text = f"demo-{app_id}"
        ET.SubElement(item, "pubDate").text = formatdate(usegmt=True)
        ET.SubElement(item, "description").text = datos[1]
        canal.append(item)
        agregados.append(app_id)

    if nuevos and not agregados:
        sys.exit("ERROR: no pude obtener datos de Steam. No cambio nada.")

    for item in anteriores[:50]:
        canal.append(item)
    ET.indent(raiz)
    ET.ElementTree(raiz).write(FEED, encoding="utf-8", xml_declaration=True)
    with open(VISTOS, "w", encoding="utf-8") as archivo:
        json.dump(vistos + agregados, archivo, indent=1)
    print(f"Agregadas al feed: {len(agregados)}.")


if __name__ == "__main__":
    main()
