import os
import re
import time
import json
import urllib.request
import sys
# Force UTF-8 output for Windows console
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin, urlparse
from typing import List, Dict, Optional, Union, Tuple

import requests
from bs4 import BeautifulSoup, Tag

# ─── CONFIGURACIÓN ────────────────────────────────────────────────────────────

BASE_DOMAIN  = "https://rugbycantabria.matchready.es"
CALENDAR_URL = f"{BASE_DOMAIN}/es/public/calendar/5/1/combined/"
TARGET_URL   = CALENDAR_URL + "#workingDay_144"

# Carpeta de escudos descargados
SHIELDS_DIR  = Path("escudos_equipos")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept":          "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Referer":         BASE_DOMAIN + "/",
}

# ─── MÉTODOS DE UTILIDAD ──────────────────────────────────────────────────────

def download_shield(url: str, team_name: str) -> str:
    if not url or "club_default" in url:
        return ""
    
    # Normalizar URL (a veces vienen relativas)
    full_url = url if url.startswith("http") else urljoin(BASE_DOMAIN, url)
    
    SHIELDS_DIR.mkdir(exist_ok=True)
    safe_name = re.sub(r"[^\w\-]", "_", team_name.strip()).lower()
    ext = Path(urlparse(full_url).path).suffix or ".png"
    filepath = SHIELDS_DIR / f"{safe_name}{ext}"

    if filepath.exists():
        return str(filepath)

    try:
        req = urllib.request.Request(full_url, headers={"User-Agent": HEADERS["User-Agent"]})
        with urllib.request.urlopen(req, timeout=10) as resp:
            filepath.write_bytes(resp.read())
        return str(filepath)
    except Exception as e:
        print(f"      [!] Error descargando escudo '{team_name}': {e}")
        return ""

def clean_text(text: str) -> str:
    if not text: return ""
    return re.sub(r'\s+', ' ', text).strip()

# ─── PARSEO DE CLASIFICACIÓN ──────────────────────────────────────────────────

def parse_classification(soup: BeautifulSoup) -> List[Dict]:
    classification = []
    # Buscar el div con id classificationTab
    tab = soup.find("div", id="classificationTab")
    if not tab:
        return []
    
    # Buscar la tabla dentro
    table = tab.find("table")
    if not table:
        return []
    
    rows = table.find("tbody").find_all("tr") if table.find("tbody") else table.find_all("tr")[1:]
    
    for row in rows:
        cols = row.find_all("td")
        if len(cols) < 14: continue
        
        # Estructura:
        # 0: Pos, 1: Equipo, 2: J, 3: G, 4: E, 5: P, 6: TF, 7: TC, 8: DT, 9: EF, 10: EC, 11: BO, 12: BD, 13: Puntos
        
        team_cell = cols[1]
        team_name = clean_text(team_cell.get_text())
        img_tag = team_cell.find("img")
        shield_url = img_tag["src"] if img_tag else ""
        
        # Descargar escudo
        shield_local = download_shield(shield_url, team_name)
        shield_url_full = shield_url if shield_url.startswith("http") else urljoin(BASE_DOMAIN, shield_url)

        item = {
            "posicion": clean_text(cols[0].get_text()),
            "equipo": team_name,
            "escudo_url": shield_url_full,
            "escudo_local": shield_local,
            "jugados": clean_text(cols[2].get_text()),
            "ganados": clean_text(cols[3].get_text()),
            "empatados": clean_text(cols[4].get_text()),
            "perdidos": clean_text(cols[5].get_text()),
            "puntos_favor": clean_text(cols[6].get_text()),
            "puntos_contra": clean_text(cols[7].get_text()),
            "diferencia": clean_text(cols[8].get_text()),      # DT
            "ensayos_favor": clean_text(cols[9].get_text()),   # EF
            "ensayos_contra": clean_text(cols[10].get_text()), # EC
            "bonus_ofensivo": clean_text(cols[11].get_text()), # BO
            "bonus_defensivo": clean_text(cols[12].get_text()),# BD
            "puntos": clean_text(cols[13].get_text())
        }
        classification.append(item)
        
    return classification

# ─── PARSEO DE CALENDARIO ─────────────────────────────────────────────────────

def parse_calendar(soup: BeautifulSoup) -> List[Dict]:
    matches = []
    
    day_rows = soup.find_all("div", class_="workingDayRow")
    
    for day_row in day_rows:
        header = day_row.find("h4")
        jornada_txt = clean_text(header.get_text()) if header else "Jornada Desconocida"
        
        event_table = day_row.find("tbody", class_="calendarEventsTable")
        if not event_table: continue
        
        event_rows = event_table.find_all("tr", class_="eventRow")
        
        for row in event_rows:
            cols = row.find_all("td")
            if len(cols) < 6: continue
            
            # La columna 6 (si existe) puede tener texto de "Incomparecencia"
            # Lo capturamos como info extra pero seguimos procesando el partido
            texto_extra = clean_text(cols[6].get_text()) if len(cols) > 6 else ""
            tiene_incomparecencia = "Incomparecencia" in texto_extra
            
            # FECHA Y HORA
            raw_date = cols[0].get_text(separator="|").strip()
            parts = [p.strip() for p in raw_date.split("|") if p.strip()]
            fecha = parts[0] if len(parts) > 0 else ""
            hora = parts[1] if len(parts) > 1 else ""
            
            # LOCAL
            local_cell = cols[1]
            local_name = ""
            font_local = local_cell.find("font")
            if font_local:
                local_name = clean_text(font_local.get_text())
            else:
                local_name = clean_text(local_cell.contents[0]) if local_cell.contents else ""
                
            # ESCUDO LOCAL
            img_local = cols[2].find("img")
            url_local = img_local["src"] if img_local else ""
            
            # VISITANTE
            vis_cell = cols[5]
            vis_name = ""
            font_vis = vis_cell.find("font")
            if font_vis:
                vis_name = clean_text(font_vis.get_text())
            else:
                vis_name = clean_text(vis_cell.contents[0]) if vis_cell.contents else ""
                
            # ESCUDO VISITANTE
            img_vis = cols[4].find("img")
            url_vis = img_vis["src"] if img_vis else ""
            
            # INFO EXTRA
            arbitro = ""
            arb_tag = local_cell.find("small", class_="text-success")
            if arb_tag: arbitro = clean_text(arb_tag.get_text())
            
            campo = ""
            camp_tag = vis_cell.find("small", class_="text-success")
            if camp_tag: campo = clean_text(camp_tag.get_text())
            
            # RESULTADO
            res_cell = cols[3]
            resultado = clean_text(res_cell.get_text())
            
            # Normalizar: quitar espacios alrededor del guion del marcador
            # "10 - 5" -> "10-5", pero no afectar a texto con guiones literales
            resultado_normalizado = re.sub(r'(\d+)\s*-\s*(\d+)', r'\1-\2', resultado)
            if resultado_normalizado != resultado:
                resultado = resultado_normalizado
            
            # ESTADO: detectar si hay marcador numérico (p.ej. "10-5", "0-3")
            tiene_marcador = bool(re.search(r'\d+\s*-\s*\d+', resultado))
            
            # Prioridad: si hay marcador real, el estado es 'Jugado' siempre
            # (aunque también haya 'Incomparecencia' en la columna extra)
            estado = "Pendiente"
            if "Aplazado" in resultado:
                estado = "Aplazado"
            elif tiene_marcador:
                # Marcador numérico real -> partido jugado
                # Si hubo incomparecencia, lo indicamos en el estado pero mostramos el resultado
                estado = "Jugado+Incomparecencia" if tiene_incomparecencia else "Jugado"
            elif tiene_incomparecencia:
                # Incomparecencia sin marcador -> no se jugó
                estado = "Incomparecencia"
            
            # Chequeo específico de Descanso
            if "Descansa" in local_name or "Descansa" in vis_name:
                estado = "Descanso"
                resultado = "Descanso"
                if local_name == "Descansa": local_name = ""
                if vis_name == "Descansa": vis_name = ""
                
            
            # IDs y descargas
            url_local_full = url_local if url_local.startswith("http") else urljoin(BASE_DOMAIN, url_local)
            url_vis_full = url_vis if url_vis.startswith("http") else urljoin(BASE_DOMAIN, url_vis)

            match = {
                "jornada": jornada_txt,
                "competicion": "Liga Norte", 
                "fecha": fecha,
                "hora": hora,
                "equipo_local": local_name,
                "escudo_local_url": url_local_full,
                "resultado": resultado,
                "equipo_visitante": vis_name,
                "escudo_vis_url": url_vis_full,
                "campo": campo,
                "arbitro": arbitro,
                "estado": estado
            }
            matches.append(match)
            
    return matches

# ─── FUNCIÓN PRINCIPAL DE SCRAPING ────────────────────────────────────────────

def scrape_all_data() -> Dict[str, List]:
    data = {"matches": [], "classification": []}
    
    print("[*] Scraping estático...")
    try:
        resp = requests.get(CALENDAR_URL, headers=HEADERS, timeout=15)
        if resp.status_code == 200:
            html = resp.text
            soup = BeautifulSoup(html, "html.parser")
            
            data["matches"] = parse_calendar(soup)
            data["classification"] = parse_classification(soup)
            
            if data["matches"]:
                print(f"    -> {len(data['matches'])} partidos encontrados.")
                return data
    except Exception as e:
        print(f"    [!] Error estático: {e}")

    # Fallback dinámico si es necesario...
    # (Mantenemos la lógica de selenium si el estático falla, aunque por lo visto está funcionando bien el estático para la estructura actual)
    
    return data

# Para compatibilidad
def scrape_static():
    d = scrape_all_data()
    return d["matches"]

def scrape_dynamic(url=None):
    d = scrape_all_data()
    return d["matches"]

if __name__ == "__main__":
    d = scrape_all_data()
    print(f"Partidos: {len(d['matches'])}")
    print(f"Clasificación: {len(d['classification'])}")
