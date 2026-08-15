# Predicción de Precios Inmobiliarios en Panamá

Pipeline end-to-end de datos: extracción web, limpieza, análisis exploratorio,
clustering y (próximamente) predicción de precios de propiedades en venta en
Panamá, usando datos reales de Encuentra24.

## La historia detrás del proyecto

El mercado inmobiliario panameño es enorme y fragmentado — miles de anuncios
dispersos entre portales, sin un lugar único que responda preguntas simples:
*¿cuánto cuesta realmente vivir en Costa del Este vs. Chitré? ¿Vale la pena
un terreno en Veraguas? ¿Cuánto "vale" un baño extra en un apartamento?*

Este proyecto responde esas preguntas construyendo un dataset propio desde
cero — sin depender de un CSV ya limpio de Kaggle — pasando por todo el
ciclo real de un proyecto de datos: extraer, ensuciarse las manos limpiando,
explorar, segmentar y (al final) predecir.

**Hallazgos clave del EDA** (ver `graficos/` para el detalle):

- Panamá (provincia) lidera con **$1,897/m²** mediano; Casco Viejo, Boquete
  y Punta Chame son las zonas más caras del país.
- El tamaño predice bien el precio en apartamentos (r=0.80) y casas (r=0.62),
  pero **casi no importa en terrenos** (r=0.21) — ahí manda la ubicación.
- Las categorías "premium" (beachfront, isla) **no** tienen mayor precio por
  m² que un apartamento común — se venden por extensión de terreno, no por
  espacio construido. El precio total sí es comparable.
- Habitaciones, baños y parking suben el precio de forma consistente, una
  vez se excluyen los datos faltantes (ver sección de limpieza).

## Arquitectura y stack

| Etapa | Herramienta |
|---|---|
| Extracción | Python — Playwright + BeautifulSoup |
| Limpieza / Ingeniería de datos | Python — Pandas, NumPy |
| EDA | Python — Matplotlib, Seaborn |
| Clustering (segmentación de mercado) | KNIME — K-Means |
| Predicción de precios (próxima fase) | Python — Scikit-Learn, XGBoost |

## Estructura del proyecto

```
panama_realestate/
├── scraper_encuentra24.py          # Fase 1a: recolecta id+url+tipo del listado
├── scraper_encuentra24_detalle.py  # Fase 1b: visita cada anuncio, extrae datos
├── scraper_fase3_limpieza.py       # Fase 3: limpieza y estandarizacion
├── exploracion_rapida.py           # Profiling rapido pre-EDA
├── eda_costo_lujo_precio.py        # Fase 4: EDA (costo real, lujo vs accesible, que mueve el precio)
├── data/
│   ├── encuentra24_raw.csv         # Salida Fase 1a (id, url, tipo)
│   ├── encuentra24_detalle.csv     # Salida Fase 1b (dataset crudo completo)
│   ├── encuentra24_limpio.csv      # Salida Fase 3 (dataset listo para analisis)
│   └── encuentra24_limpio.xlsx     # Mismo dataset, en Excel (para KNIME)
├── graficos/
│   ├── 1a_precio_m2_por_provincia.png
│   ├── 1b_top10_localidades.png
│   ├── 2_precio_por_tipo_propiedad.png
│   ├── 3a_area_vs_precio.png
│   └── 3b_amenities_vs_precio.png
└── README.md
```

## Cómo ejecutarlo (paso a paso)

### 1. Instalar dependencias

```bash
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # Mac/Linux

pip install playwright beautifulsoup4 pandas numpy openpyxl lxml matplotlib seaborn
playwright install chromium
```

### 2. Fase 1a — Recolectar URLs de anuncios

```bash
python scraper_encuentra24.py
```

Recorre el listado de venta en Encuentra24 y guarda `data/encuentra24_raw.csv`
con `id`, `url` y `tipo` de cada anuncio. Ajusta `MAX_PAGES` en el script
(`None` = todas las páginas).

### 3. Fase 1b — Extraer el detalle de cada anuncio

```bash
python scraper_encuentra24_detalle.py
```

Visita cada URL del CSV anterior y extrae nombre, precio, área, habitaciones,
baños, parking, provincia y localidad. Genera `data/encuentra24_detalle.csv`.
Soporta **reanudación automática**: si se interrumpe, vuelve a correrlo y
retoma donde se quedó. Ajusta `MAX_ANUNCIOS` (`None` = todo el dataset).

### 4. Fase 3 — Limpieza

```bash
python scraper_fase3_limpieza.py
```

Normaliza provincias, rellena/marca datos faltantes, calcula `precio_por_m2`,
y marca outliers (sin eliminarlos) por tipo de propiedad. Genera
`data/encuentra24_limpio.csv` y `.xlsx`.

### 5. Exploración rápida y EDA

```bash
python exploracion_rapida.py       # dimension, tipos, nulos, conteos
python eda_costo_lujo_precio.py    # graficos + respuestas de negocio
```

Los gráficos se guardan en `graficos/`.

### 6. Clustering (KNIME)

Cargar `data/encuentra24_limpio.xlsx` en KNIME. Workflow: filtrar
apartamento+casa → excluir outliers → manejar nulos → normalizar (Z-score)
→ K-Means (k=4) → Silhouette Coefficient → visualizar segmentos.

## Dependencias

```
playwright
beautifulsoup4
pandas
numpy
openpyxl
lxml
matplotlib
seaborn
```

Más KNIME Analytics Platform (nodos nativos, sin dependencias extra) para
la fase de clustering.

## Estado del proyecto

- [x] Fase 1a — Extracción de URLs
- [x] Fase 1b — Extracción de detalle
- [x] Fase 3 — Limpieza e ingeniería de datos
- [x] Fase 4 — EDA
- [x] Fase 5 — Clustering en KNIME (en curso)
- [x] Fase 6 — Feature engineering (One-Hot, target encoding)
- [ ] Fase 7 — Modelado predictivo (Random Forest, XGBoost)
- [ ] Fase 8 — Evaluación final y documentación de resultados

## Resultados esperados (fases pendientes)

- **Clustering**: 3-5 segmentos de mercado residencial interpretables
  (ej. "económico interior", "medio ciudad", "premium ciudad").
- **Modelo predictivo**: estimador de precio con MAE/RMSE reportado,
  evaluado por tipo de propiedad (dado que casa/apartamento se comportan
  distinto a tierra, como ya mostró el EDA).
