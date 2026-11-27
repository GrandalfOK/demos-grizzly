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
PUBLICADOS = "publicados.json"
MAXIMO_POR_VEZ = 10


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
        return datos["name"], resumen.strip(), datos.get("header_image", "")
    except Exception as error:
        print(f"Aviso: no pude leer el juego {app_id} en Steam ({error}). Se reintenta despues.")
        return None


def actualizar_feed():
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


def leer_lista(ruta):
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8") as archivo:
        return json.load(archivo)


def enviar_a_discord(webhook, app_id, nombre, resumen, imagen):
    if len(resumen) > 350:
        resumen = resumen[:347].rsplit(" ", 1)[0] + "..."
    enlace = f"https://store.steampowered.com/app/{app_id}/"
    tarjeta = {
        "title": f"\U0001F3AE {nombre}"[:256],
        "url": enlace,
        "description": f"{resumen}\n\n\U0001F449 [Ver el juego y probar la demo en Steam]({enlace})",
        "color": 0x74ACDF,
        "footer": {"text": "La Cueva del Grizzly \U0001F43B | Demos argentinas"},
    }
    if imagen:
        tarjeta["image"] = {"url": imagen}
    cuerpo = json.dumps({
        "content": "\U0001F1E6\U0001F1F7 **\u00a1Demo argentina para probar!**",
        "embeds": [tarjeta],
        "allowed_mentions": {"parse": []},
    }).encode("utf-8")
    pedido = urllib.request.Request(webhook, data=cuerpo, headers={
        "Content-Type": "application/json",
        "User-Agent": "DiscordBot (https://github.com/GrandalfOK/demos-grizzly, 1.0)",
    })
    with urllib.request.urlopen(pedido, timeout=30):
        pass


def publicar(vistos_antes):
    webhook = os.environ.get("DISCORD_WEBHOOK", "").strip()
    if not webhook:
        print("Aviso: falta el secreto DISCORD_WEBHOOK. No publico en Discord.")
        return
    if os.path.exists(PUBLICADOS):
        publicados = leer_lista(PUBLICADOS)
    else:
        # Primera vez: no repetir las anteriores, salvo una como muestra.
        publicados = vistos_antes[:-1]
    pendientes = [i for i in leer_lista(VISTOS) if i not in publicados]
    fallo = None
    enviados = 0
    for app_id in pendientes[:MAXIMO_POR_VEZ]:
        datos = datos_de_steam(app_id)
        if datos is None:
            continue
        try:
            enviar_a_discord(webhook, app_id, *datos)
        except Exception as error:
            fallo = type(error).__name__ + " " + str(getattr(error, "code", ""))
            break
        publicados.append(app_id)
        enviados += 1
        time.sleep(2)
    with open(PUBLICADOS, "w", encoding="utf-8") as archivo:
        json.dump(publicados, archivo, indent=1)
    print(f"Publicadas en Discord: {enviados}.")
    if fallo:
        sys.exit(f"ERROR al publicar en Discord: {fallo}")


def main():
    vistos_antes = leer_lista(VISTOS)
    actualizar_feed()
    publicar(vistos_antes)


if __name__ == "__main__":
    main()
