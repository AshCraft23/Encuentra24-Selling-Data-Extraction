"""
FASE 1b - Enriquecimiento de detalle (Encuentra24)
Soporta los DOS formatos de anuncio de Encuentra24:
  - PREMIUM: nombre/precio/localidad viven en .d3-property-headline
  - NORMAL:  precio/area viven en .d3-property-insight (dt/dd),
             localidad vive en .d3-property-details__detail-label

Como correrlo:
    python scraper_encuentra24_detalle.py
Requiere data/encuentra24_raw.csv (salida de la Fase 1a) con columnas: id, url, tipo
"""

import re
import csv
import json
import time
import random
import os
from datetime import datetime
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

INPUT_CSV = "data/encuentra24_raw.csv"
OUTPUT_CSV = "data/encuentra24_detalle.csv"
OUTPUT_EXCEL = "data/encuentra24_detalle.xlsx"

MAX_ANUNCIOS = None  # Cambiar a None para procesar el dataset completo.

CSV_FIELDS = [
    "id", "fuente", "tipo", "tipo_propiedad", "nombre",
    "precio", "area_m2", "habitaciones", "banos", "parking",
    "provincia", "localidad", "url", "fecha_extraccion",
]

CATEGORIAS_BREADCRUMB = {
    "houses": "casa", "apartments": "apartamento", "land": "tierra",
    "beachfront": "beachfront", "farms": "granja",
    "business property": "propiedad_de_negocio", "commercial": "comercial",
    "offices": "oficina", "buildings": "otros", "island properties": "isla",
    "parking lots, burial plot, others": "otros", "new properties": "construccion",
}

# Distrito/corregimiento -> provincia. Se amplia a medida que aparecen
# localidades nuevas en los datos reales (columna 'localidad' sin provincia).
MAPA_DISTRITO_PROVINCIA = {
    # Panama (ciudad y alrededores)
    "san miguelito": "Panamá", "panama city": "Panamá", "pacora": "Panamá",
    "juan diaz": "Panamá", "juan díaz": "Panamá", "tocumen": "Panamá",
    "brisas del golf": "Panamá", "costa del este": "Panamá", "punta pacifica": "Panamá",
    "punta pacífica": "Panamá", "coco del mar": "Panamá", "paitilla": "Panamá",
    "bella vista": "Panamá", "casco viejo": "Panamá", "san francisco": "Panamá",
    "clayton": "Panamá", "chilibre": "Panamá", "las cumbres": "Panamá",
    # Panama Oeste
    "arraijan": "Panamá Oeste", "arraiján": "Panamá Oeste", "la chorrera": "Panamá Oeste",
    "capira": "Panamá Oeste", "san carlos": "Panamá Oeste", "chame": "Panamá Oeste",
    "panama pacifico": "Panamá Oeste", "panamá pacífico": "Panamá Oeste",
    # Chiriqui
    "david": "Chiriquí", "boquete": "Chiriquí", "volcan": "Chiriquí", "volcán": "Chiriquí",
    "bugaba": "Chiriquí", "dolega": "Chiriquí", "gualaca": "Chiriquí",
    # Herrera
    "pese": "Herrera", "pesé": "Herrera", "chitre": "Herrera", "chitré": "Herrera",
    "las minas": "Herrera", "ocu": "Herrera", "ocú": "Herrera", "parita": "Herrera",
    # Los Santos
    "las tablas": "Los Santos", "pedasi": "Los Santos", "pedasí": "Los Santos",
    "guarare": "Los Santos", "guararé": "Los Santos", "tonosi": "Los Santos",
    # Cocle
    "penonome": "Coclé", "penonomé": "Coclé", "anton": "Coclé", "antón": "Coclé",
    "coronado": "Coclé", "aguadulce": "Coclé", "nata": "Coclé", "natá": "Coclé",
    # Colon
    "colon": "Colón", "colón": "Colón", "portobelo": "Colón",
    # Veraguas
    "santiago": "Veraguas", "sona": "Veraguas", "soná": "Veraguas",
    # Bocas del Toro
    "bocas del toro": "Bocas del Toro", "changuinola": "Bocas del Toro", "almirante": "Bocas del Toro",
}


# ----------------------------------------------------------------------
# JSON-LD (fuente secundaria, no siempre presente)
# ----------------------------------------------------------------------

def extraer_json_ld(soup) -> dict:
    for script in soup.find_all("script", type="application/ld+json"):
        if not script.string:
            continue
        try:
            data = json.loads(script.string)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and data.get("@type") == "Product":
            return data
    return {}


# ----------------------------------------------------------------------
# FORMATO PREMIUM: .d3-property-headline
# ----------------------------------------------------------------------

def extraer_premium(soup) -> dict:
    bloque = soup.select_one(".d3-property-headline")
    if not bloque:
        return {}

    resultado = {}
    titulo = bloque.select_one(".d3-property-headline__title")
    if titulo:
        resultado["nombre"] = titulo.get_text(strip=True)

    for elemento in bloque.select(".d3-property-headline__text-element"):
        texto = elemento.get_text(strip=True)
        if not texto:
            continue
        clases = elemento.get("class", [])
        if any("--price" in c for c in clases):
            m = re.search(r"[\d,]+(?:\.\d+)?", texto)
            if m:
                resultado["precio"] = m.group(0).replace(",", "")
        elif "localidad" not in resultado:
            resultado["localidad"] = texto

    return resultado


# ----------------------------------------------------------------------
# FORMATO NORMAL: .d3-property-insight (dt/dd) + .d3-property-details__detail-label
# ----------------------------------------------------------------------

def extraer_atributos_insight(soup) -> dict:
    """Etiqueta -> valor desde los bloques dt/dd (Price, Bedrooms, Lot Size in m2...)."""
    resultado = {}
    for bloque in soup.select(".d3-property-insight__attribute"):
        dt = bloque.find("dt")
        dd = bloque.find("dd")
        if dt and dd:
            etiqueta = dt.get_text(strip=True).lower()
            valor = dd.get_text(strip=True)
            resultado[etiqueta] = valor
    return resultado


def buscar_por_patrones(atributos: dict, patrones: list) -> str:
    for etiqueta, valor in atributos.items():
        if any(p in etiqueta for p in patrones):
            return valor
    return None


def extraer_localidad_normal(soup) -> str:
    """Lee 'Location' desde los bloques .d3-property-details__detail-label."""
    for bloque in soup.select(".d3-property-details__detail-label"):
        p = bloque.find("p", class_="d3-property-details__detail")
        if not p:
            continue
        valor = p.get_text(strip=True)
        etiqueta = bloque.get_text(" ", strip=True).replace(valor, "").strip().lower()
        if etiqueta == "location":
            return valor
    return None


def extraer_nombre_normal(soup) -> str:
    nodo = soup.select_one(".d3-property-details__title")
    return nodo.get_text(strip=True) if nodo else None


# ----------------------------------------------------------------------
# CLASIFICACION Y GEOGRAFIA
# ----------------------------------------------------------------------

def extraer_breadcrumb(soup) -> list:
    nodos = soup.select("ul.d3-breadcrumb__list li.d3-breadcrumb__list-element > a[itemprop='item'] span[itemprop='name']")
    return [n.get_text(strip=True) for n in nodos]


def derivar_tipo_propiedad(breadcrumb: list) -> str:
    for texto in breadcrumb:
        texto_lower = texto.strip().lower()
        if texto_lower in CATEGORIAS_BREADCRUMB:
            return CATEGORIAS_BREADCRUMB[texto_lower]
    return "otros"


def derivar_provincia(localidad: str, breadcrumb: list) -> str:
    # 1) Diccionario distrito/corregimiento -> provincia (mas confiable)
    if localidad:
        provincia = MAPA_DISTRITO_PROVINCIA.get(localidad.strip().lower())
        if provincia:
            return provincia
    # 2) Respaldo: "Province of X" en el breadcrumb
    for texto in breadcrumb:
        m = re.search(r"Province\s+of\s+(.+)", texto, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    # 3) Respaldo: nombre de provincia suelto en el breadcrumb (ej. "Panamá Oeste")
    for texto in breadcrumb:
        if texto.strip() in set(MAPA_DISTRITO_PROVINCIA.values()):
            return texto.strip()
    return None


def limpiar_numero(texto) -> str:
    if texto is None:
        return None
    m = re.search(r"[\d.]+", str(texto).replace(",", ""))
    return m.group(0) if m else None


# ----------------------------------------------------------------------
# EXTRACCION PRINCIPAL
# ----------------------------------------------------------------------

def extraer_detalle_anuncio(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")

    json_ld = extraer_json_ld(soup)
    offers = json_ld.get("offers", {}) or {}
    breadcrumb = extraer_breadcrumb(soup)
    atributos = extraer_atributos_insight(soup)
    premium = extraer_premium(soup)

    # --- nombre: premium > titulo normal > JSON-LD ---
    nombre = premium.get("nombre") or extraer_nombre_normal(soup) or json_ld.get("name")

    # --- precio: premium > insight dt/dd (Price) > JSON-LD ---
    precio = premium.get("precio") or limpiar_numero(buscar_por_patrones(atributos, ["price"])) or limpiar_numero(offers.get("price"))

    # --- area: insight dt/dd (Lot Size / m2 of construction) ---
    area_m2 = limpiar_numero(buscar_por_patrones(atributos, ["m²", "m2", "lot size"]))

    # --- localidad: premium > bloque de detalle 'Location' ---
    localidad = premium.get("localidad") or extraer_localidad_normal(soup)

    return {
        "fuente": "Encuentra24",
        "tipo_propiedad": derivar_tipo_propiedad(breadcrumb),
        "nombre": nombre,
        "precio": precio,
        "area_m2": area_m2,
        "habitaciones": limpiar_numero(buscar_por_patrones(atributos, ["bedroom"])),
        "banos": limpiar_numero(buscar_por_patrones(atributos, ["bathroom"])),
        "parking": limpiar_numero(buscar_por_patrones(atributos, ["parking"])),
        "provincia": derivar_provincia(localidad, breadcrumb),
        "localidad": localidad,
    }


# ----------------------------------------------------------------------
# LOOP PRINCIPAL
# ----------------------------------------------------------------------

def leer_anuncios_fase1a() -> list:
    with open(INPUT_CSV, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def guardar_checkpoint(fila: dict, path: str):
    existe = os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if not existe:
            writer.writeheader()
        writer.writerow(fila)


def leer_ids_ya_procesados(path: str) -> set:
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8-sig") as f:
        return {fila["id"] for fila in csv.DictReader(f)}


def correr_fase1b():
    os.makedirs("data", exist_ok=True)

    ids_ya_procesados = leer_ids_ya_procesados(OUTPUT_CSV)
    if ids_ya_procesados:
        print(f"Reanudando: {len(ids_ya_procesados)} anuncios ya estaban en {OUTPUT_CSV}, se van a saltar.")

    anuncios = leer_anuncios_fase1a()
    if MAX_ANUNCIOS:
        anuncios = anuncios[:MAX_ANUNCIOS]

    pendientes = [a for a in anuncios if a.get("id") not in ids_ya_procesados]
    print(f"Anuncios totales: {len(anuncios)} | Pendientes por procesar: {len(pendientes)}")

    REINICIAR_NAVEGADOR_CADA = 200  # evita que la sesion se "ensucie" en corridas largas

    browser = None
    page = None

    with sync_playwright() as p:

        def abrir_navegador():
            nav = p.chromium.launch(headless=True)
            pag = nav.new_page(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                )
            )
            return nav, pag

        browser, page = abrir_navegador()

        for i, anuncio in enumerate(pendientes, start=1):
            if i > 1 and (i - 1) % REINICIAR_NAVEGADOR_CADA == 0:
                print("   [Mantenimiento] Reiniciando el navegador para evitar bloqueos...")
                browser.close()
                browser, page = abrir_navegador()
                time.sleep(5)

            url = "".join(anuncio.get("url", "").split()).strip()
            if not url.startswith("http"):
                print(f"[{i}/{len(pendientes)}] URL invalida, se ignora: '{url}'")
                continue

            hora = datetime.now().strftime("%H:%M:%S")
            print(f"[{i}/{len(pendientes)}] ({hora}) {url}")
            try:
                page.goto(url, timeout=30000, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
                detalle = extraer_detalle_anuncio(page.content())
            except Exception as e:
                print(f"   Error: {e}")
                continue

            fila = {
                "id": anuncio.get("id"),
                "tipo": anuncio.get("tipo"),
                "url": url,
                "fecha_extraccion": datetime.now().strftime("%Y-%m-%d"),
                **detalle,
            }
            guardar_checkpoint(fila, OUTPUT_CSV)
            time.sleep(random.uniform(2, 4))

        browser.close()

    exportar_a_excel()


def exportar_a_excel():
    import pandas as pd
    if os.path.exists(OUTPUT_CSV):
        df = pd.read_csv(OUTPUT_CSV, encoding="utf-8-sig")
        df.to_excel(OUTPUT_EXCEL, index=False)
        print(f"Excel generado en: {OUTPUT_EXCEL}")


if __name__ == "__main__":
    correr_fase1b()