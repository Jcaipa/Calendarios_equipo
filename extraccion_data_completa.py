import json
import os
import re
from datetime import datetime, timedelta
import pytz
import pandas as pd
from difflib import get_close_matches
from dotenv import load_dotenv

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials as UserCredentials
from google.oauth2.service_account import Credentials as ServiceAccountCredentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import gspread

# -------------------------
# Cargar variables de entorno
# -------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, '.env'))

# -------------------------
# Configuracion General
# -------------------------
TIMEZONE = os.getenv('TIMEZONE', 'America/Bogota')
tz = pytz.timezone(TIMEZONE)

# Para corrida diaria: solo eventos de ayer
yesterday = datetime.now(tz) - timedelta(days=1)
START_DATE = yesterday.replace(hour=0, minute=0, second=0, microsecond=0)
END_DATE = yesterday.replace(hour=23, minute=59, second=59, microsecond=999999)

CALENDAR_SCOPES = ['https://www.googleapis.com/auth/calendar.readonly']
TOKEN_FILE = os.path.join(BASE_DIR, os.getenv('TOKEN_FILE', 'token.json'))

SHEETS_SCOPES = ['https://www.googleapis.com/auth/spreadsheets', 'https://www.googleapis.com/auth/spreadsheets.readonly']

SPREADSHEET_ID = os.getenv('SPREADSHEET_ID', '')
SPREADSHEET_DESTINO_ID = os.getenv('SPREADSHEET_DESTINO_ID', '')
SPREADSHEET_CORREOS_ID = os.getenv('SPREADSHEET_CORREOS_ID', '')

# Credenciales desde .env (JSON embebido, sin archivos externos)
SERVICE_ACCOUNT_INFO = json.loads(os.getenv('SERVICE_ACCOUNT_JSON', '{}'))
OAUTH_CLIENT_CONFIG = json.loads(os.getenv('OAUTH_CLIENT_CONFIG_JSON', '{}')) 

# -------------------------
# Funciones Auxiliares
# -------------------------
def limpiar_patron(patron):
    """Limpia los patrones eliminando caracteres especiales, pero conservando ':' y '-'"""
    patron = str(patron)
    patron = re.sub(r'[^\w:-]', '', patron)
    patron = re.split(r'[:-]', patron)[0]
    return patron.strip().lower()

def filtrar_tareas_similares(df, Exclusiones, threshold=0.7):
    """Filtra las tareas que coincidan con los patrones de exclusión"""
    patrones = [str(e).strip().lower() for e in Exclusiones['Patron de Exclusion'].dropna()]
    indices_a_eliminar = []

    for i, tarea in enumerate(df['tarea']):
        tarea_normalizada = str(tarea).strip().lower()
        coincidencia_parcial = any(p in tarea_normalizada or tarea_normalizada in p for p in patrones)
        coincidencia_difusa = bool(get_close_matches(tarea_normalizada, patrones, n=1, cutoff=threshold))

        if coincidencia_parcial or coincidencia_difusa:
            indices_a_eliminar.append(i)

    return df.drop(index=indices_a_eliminar).reset_index(drop=True)

def asignar_proyecto(df_filtrado, Proyectos_df, threshold=0.7):
    """Asigna el nombre del proyecto en base a similitud difusa y limpieza"""
    patrones_proyectos = {}
    for _, row in Proyectos_df.iterrows():
        proyecto = str(row['Proyecto']).strip()
        patrones_raw = str(row['Patterns']).split(',')
        patrones_limpios = [limpiar_patron(p) for p in patrones_raw if p.strip()]
        for patron in patrones_limpios:
            patrones_proyectos[patron] = proyecto

    todos_proyectos = list(Proyectos_df['Proyecto'].unique())
    clientes_extra = [
        "Porsche Col", "VW", "Centro Eleva", "EPIK", "PEI", "Comfenalco", "GHL", 
        "JJ Marine", "Colmédica", "Sinergia", "Terpel", "Estación terpel", "Ivoclar", 
        "PUMA", "CRM B2B Terpel", "Greenpass", "Cangrejo", "GPMD Terpel", "Elios", 
        "IFB", "Aragon", "Cusezar", "ATL", "Unibol", "Visology", "Autocom", 
        "Cuzesar", "Versania", "ARS", "GODO", "ShopyDale", "Kleenex", "Pupcup", "Icaro",
        "SierraCol", "Keralty", "3Oceans", "Kimberly Clark", "Mauricio Cardenas", "Cetera", "Dify", "Tes Horizon", "Cupra", "Conagra",
        "KLM", "Storicard"
    ]
    todos_proyectos.extend(clientes_extra)
    
    resultado = []
    
    # Mapeo de abreviaciones mejorado para precisión (UA, PEI, CACI, etc.)
    abreviaciones = {
        "clic": "Clic", "synapse": "Synapse", "cusezar": "Cusezar", "cuse": "Cusezar",
        "cuz": "Cusezar", "cus": "Cusezar", "ua": "Under Armour", "pei": "PEI", "pe": "PEI",
        "caci": "CACI", "la tilde": "CACI", "tilde": "CACI", "latilde": "CACI", "porsche": "Porsche Col", "pors": "Porsche Col", "porsh": "Porsche Col", "vw": "VW", "ghl": "GHL", "gh": "GHL",
        "comfenalco": "Comfenalco", "comf": "Comfenalco", "colmédica": "Colmédica", "colmedica": "Colmédica", "colmi": "Colmédica",
        "sinergia": "Sinergia", "sine": "Sinergia", "terpel": "Terpel", "terp": "Terpel",
        "ivoclar": "Ivoclar", "ivo": "Ivoclar", "puma": "PUMA", "greenpass": "Greenpass", "green": "Greenpass",
        "cangrejo": "Cangrejo", "cang": "Cangrejo", "elios": "Elios", "ifb": "IFB", "aragon": "Aragon",
        "ara": "Aragon", "atl": "ATL", "unibol": "Unibol", "uni": "Unibol", "visology": "Visology",
        "vis": "Visology", "viso": "Visology", "autocom": "Autocom", "auto": "Autocom", "versania": "Versania", "vers": "Versania",
        "ars": "ARS", "godo": "GODO", "shopydale": "ShopyDale", "shop": "ShopyDale",
        "kleenex": "Kleenex", "pupcup": "Pupcup", "epik": "EPIK", "icaro": "Icaro",
        "sierracol": "SierraCol", "srcol": "SierraCol", "keralty": "Keralty", "eleva": "Centro Eleva",
        "3oceans": "3Oceans", "kimberly clark": "Kimberly Clark", "kimberly": "Kimberly Clark", "kc": "Kimberly Clark",
        "mc": "Mauricio Cardenas", "mauricio cardenas": "Mauricio Cardenas", "cetera": "Cetera", "dify": "Dify",
        "tes horizon": "Tes Horizon", "horizon": "Tes Horizon", "fun friday": "Antpack", "all hands": "Antpack", "pulse": "Antpack", "puylse": "Antpack", "apoyo": "Antpack", "bloque": "Antpack", "queremos conocerte": "Antpack", "quewremos conocewrte": "Antpack", "1-1": "Antpack", "1 a 1": "Antpack", "one to one": "Antpack", "sos": "Antpack", "s.o.s": "Antpack", "cupra": "Cupra", "conagra": "Conagra", "tes": "Tes Horizon",
        "klm": "KLM", "storicard": "Storicard", "stori": "Storicard", "vs": "Icaro"
    }
    # Etiquetas genéricas
    tags_genericos = {"ap-int": "Antpack", "ap-cus": "Cusezar"}

    for tarea, persona in zip(df_filtrado['tarea'], df_filtrado['persona']):
        tarea_lower = str(tarea).lower()
        proyecto_asignado = 'desconocido'

        # 0. Revisar si la tarea comienza con un prefijo explícito (Ej: CUS-624)
        match_prefix = re.match(r'^[^a-z]*([a-z]+)', tarea_lower)
        if match_prefix:
            pref = match_prefix.group(1)
            if pref in abreviaciones:
                proyecto_asignado = abreviaciones[pref]

        # 1. Buscar primero clientes específicos (prioridad total)
        # Usamos regex con límites de palabra \b para evitar que "ua" coincida con "guardia"
        if proyecto_asignado == 'desconocido':
            for abr in sorted(abreviaciones.keys(), key=len, reverse=True):
                pattern = rf'(?:\b|[:-]|_){re.escape(abr)}(?:\b|[:-]|_)'
                if re.search(pattern, tarea_lower):
                    # Evitar falsos positivos comunes con la palabra "clic"
                    if abr == 'clic' and re.search(r'\b(hacer|dar|un|el|al|doble)\s+clic\b', tarea_lower):
                        continue
                    proyecto_asignado = abreviaciones[abr]
                    break

        # 2. Si es desconocido, buscar en etiquetas genéricas (AP-INT / AP-CUS)
        if proyecto_asignado == 'desconocido':
            for tag, proj_name in tags_genericos.items():
                if tag in tarea_lower:
                    proyecto_asignado = proj_name
                    break

        # 3. Buscar coincidencia en patrones oficiales del sheet si aún no tenemos cliente claro
        if proyecto_asignado in ['desconocido', 'Antpack']:
            for patron, proyecto in patrones_proyectos.items():
                p_low = str(patron).lower().strip()
                if not p_low: continue
                # Aplicamos también regex aquí para evitar que "a" o "i" hagan match con todo
                pattern = rf'(?:\b|[:-]|_){re.escape(p_low)}(?:\b|[:-]|_)'
                if re.search(pattern, tarea_lower):
                    proyecto_asignado = proyecto
                    break

        # 4. Similitud ortográfica difusa con la primera palabra significativa
        if proyecto_asignado == 'desconocido':
            # Tomar la primera palabra de la tarea para intentar match
            tarea_split = re.split(r'[:-]|\s', tarea_lower)[0]
            similares = get_close_matches(tarea_split, [p.lower() for p in todos_proyectos], n=1, cutoff=threshold)
            if similares:
                proyecto_asignado = next(p for p in todos_proyectos if p.lower() == similares[0])

        # 5. Regla por defecto para Natalia Iragorri
        if proyecto_asignado == 'desconocido' and persona == 'natalia.iragorri@antpack.co':
            proyecto_asignado = 'Antpack'

        resultado.append(proyecto_asignado)

    df_filtrado['Proyecto'] = resultado
    return df_filtrado


def main():
    # -------------------------
    # 1. Leer Correos Oficiales (Base Empleados)
    # -------------------------
    print("🤖 Conectando a Sheets para obtener Correos Oficiales...")
    creds_sheets = ServiceAccountCredentials.from_service_account_info(SERVICE_ACCOUNT_INFO, scopes=SHEETS_SCOPES)
    service_sheets = build('sheets', 'v4', credentials=creds_sheets)
    
    res_correos = service_sheets.spreadsheets().values().get(spreadsheetId=SPREADSHEET_CORREOS_ID, range='Correos Antpack al 25-03-2026').execute()
    val_correos = res_correos.get('values', [])
    df_correos = pd.DataFrame(val_correos[1:], columns=val_correos[0])
    
    # Encontrar columnas dinámicamente
    col_correo = None
    col_nombre = None
    col_rol = None
    for col in df_correos.columns:
        if df_correos[col].astype(str).str.contains('@').any(): col_correo = col
        elif 'nombre' in str(col).lower() or 'empleado' in str(col).lower(): col_nombre = col
        elif 'rol' in str(col).lower() or 'cargo' in str(col).lower(): col_rol = col

    if not col_correo: col_correo = df_correos.columns[1]
    if not col_nombre: col_nombre = df_correos.columns[0]
        
    df_correos[col_correo] = df_correos[col_correo].astype(str).str.strip().str.lower()
    df_correos[col_nombre] = df_correos[col_nombre].astype(str).str.strip()

    # Ignorar a Juan Cubillos
    df_correos = df_correos[~df_correos[col_nombre].str.lower().str.contains("juan cubillos", na=False)]
    
    # Crear diccionario para usar Nombre oficial unificado (y Roles si existen)
    nombres_oficiales = dict(zip(df_correos[col_correo], df_correos[col_nombre]))
    if col_rol:
        roles_oficiales = dict(zip(df_correos[col_correo], df_correos[col_rol]))
    else:
        roles_oficiales = {}
        
    correos_empleados = set(df_correos[col_correo].tolist())

    # -------------------------
    # 2. Leer Reglas (Proyectos / Exclusiones)
    # -------------------------
    print("🤖 Cargando reglas y exclusiones...")
    res_proyectos = service_sheets.spreadsheets().values().get(spreadsheetId=SPREADSHEET_ID, range='Proyectos').execute()
    val_proyectos = res_proyectos.get('values', [])
    Proyectos_df = pd.DataFrame(val_proyectos[1:], columns=val_proyectos[0])

    res_exclusiones = service_sheets.spreadsheets().values().get(spreadsheetId=SPREADSHEET_ID, range='Exclusiones').execute()
    val_exclusiones = res_exclusiones.get('values', [])
    Exclusiones = pd.DataFrame(val_exclusiones[1:], columns=val_exclusiones[0])

    # -------------------------
    # 3. Autenticar y Extraer Calendarios Accesibles
    # -------------------------
    print("🤖 Autenticando Calendar...")
    creds_cal = None
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, 'r') as f:
            token_info = json.load(f)
        creds_cal = UserCredentials.from_authorized_user_info(token_info, CALENDAR_SCOPES)
    if not creds_cal or not creds_cal.valid:
        if creds_cal and creds_cal.expired and creds_cal.refresh_token:
            try:
                creds_cal.refresh(Request())
            except Exception:
                print("Token invalido o cuenta eliminada. Re-autenticando...")
                os.remove(TOKEN_FILE)
                creds_cal = None
        if not creds_cal:
            flow = InstalledAppFlow.from_client_config(OAUTH_CLIENT_CONFIG, CALENDAR_SCOPES)
            creds_cal = flow.run_local_server(port=8080)
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds_cal.to_json())

    service_cal = build('calendar', 'v3', credentials=creds_cal)
    
    print("🔍 Verificando cruce entre calendarios accesibles y base de empleados...")
    calendarios_accesibles = set()
    page_token = None
    while True:
        calendar_list = service_cal.calendarList().list(pageToken=page_token).execute()
        for entry in calendar_list.get('items', []):
            calendarios_accesibles.add(entry.get('id', '').lower())
        page_token = calendar_list.get('nextPageToken')
        if not page_token: break

    # Solo procesar calendarios de los empleados en la base
    calendar_ids = correos_empleados.intersection(calendarios_accesibles)
    print(f"📊 Se procesarán las tareas de {len(calendar_ids)} calendarios de empleados únicos.")

    # -------------------------
    # 4. Extraer Eventos con Paginación
    # -------------------------
    all_events = []
    for calendar_id in calendar_ids:
        nombre_oficial = nombres_oficiales.get(calendar_id, calendar_id)
        print(f"📅 Extrayendo eventos de: {nombre_oficial} ({calendar_id})")
        
        page_token = None
        while True:
            events_result = service_cal.events().list(
                calendarId=calendar_id, timeMin=START_DATE.isoformat(), timeMax=END_DATE.isoformat(),
                singleEvents=True, orderBy='startTime', pageToken=page_token
            ).execute()
            events = events_result.get('items', [])

            for event in events:
                is_accepted = False
                if 'attendees' in event:
                    is_accepted = any(att.get('email') == calendar_id and att.get('responseStatus') == 'accepted' for att in event['attendees'])
                is_organizer = event.get('organizer', {}).get('email') == calendar_id
                
                if not (is_accepted or is_organizer):
                    continue

                summary = event.get('summary', '(Sin título)')
                summary_lower = summary.lower()

                # Excluir tareas comunes, almuerzos, días libres o ausencias
                # Usamos re.search con límite de palabra \b para evitar excluir tareas que contengan "cita" como "capacitación"
                exclusion_words = [
                    'daily', 'busy', 'almuerzo', 'alumerzo', 'día libre', 'dia libre', 'vacaciones', 
                    'incapacidad', 'ausente', 'cita medica virtual', 'cita medica', 'cita médica', 
                    'beneficios en salud', 'casa', 'sin conexion', 'sin conexión', 'sin internet', 
                    'cita doctora', 'día de la familia', 'dia de la familia', 'día compensatorio', 
                    'dia compensatorio', 'fuera de la oficina', 'fuera de oficina', 'fuera d ela oficvina',
                    'ooo', 'out of office', 'cita'
                ]
                
                excluir = False
                for word in exclusion_words:
                    if re.search(rf'\b{re.escape(word)}\b', summary_lower):
                        excluir = True
                        break
                
                if excluir:
                    continue

                start = event['start'].get('dateTime') or event['start'].get('date')
                end = event['end'].get('dateTime') or event['end'].get('date')

                if 'T' in start and 'T' in end:
                    start_dt = datetime.fromisoformat(start).astimezone(tz)
                    end_dt = datetime.fromisoformat(end).astimezone(tz)
                    duration_hours = round((end_dt - start_dt).total_seconds() / 3600, 2)
                    all_events.append({
                        'persona': calendar_id, 'nombre': nombre_oficial, 'tarea': summary,
                        'fecha': start_dt.date().isoformat(), 'mes': start_dt.strftime('%m'), 'duración_horas': duration_hours
                    })
                else:
                    fecha = datetime.fromisoformat(start).date()
                    all_events.append({
                        'persona': calendar_id, 'nombre': nombre_oficial, 'tarea': summary,
                        'fecha': fecha.isoformat(), 'mes': fecha.strftime('%m'), 'duración_horas': None
                    })
            
            page_token = events_result.get('nextPageToken')
            if not page_token:
                break

    df_eventos = pd.DataFrame(all_events)

    if df_eventos.empty:
        print("❌ No se encontraron eventos en los calendarios especificados.")
        return

    # -------------------------
    # 5. Limpieza, Duplicados y Proyectos
    # -------------------------
    print(f"🧹 Eventos extraídos: {len(df_eventos)}")
    
    # ⭐️ ELIMINAR DUPLICADOS por (Nombre Unificado, Tarea y Fecha)
    df_eventos = df_eventos.drop_duplicates(subset=['nombre', 'tarea', 'fecha'], keep='first').reset_index(drop=True)
    print(f"🧹 Eventos tras eliminar duplicados de correos unificados y multi-invitaciones: {len(df_eventos)}")

    # Filtrar Exclusiones
    df_filtrado = filtrar_tareas_similares(df_eventos, Exclusiones)
    print(f"🧹 Eventos tras aplicar Exclusiones de la empresa: {len(df_filtrado)}")
    
    # Asignar Proyecto
    df_final = asignar_proyecto(df_filtrado, Proyectos_df)
    
    # Asignar Rol
    df_final['Rol'] = df_final['persona'].map(roles_oficiales).fillna('Empleado')
    df_final["ID"] = df_final["tarea"].str.split(":").str[0]

    df_final_clean = df_final.fillna("")
    df_final_clean = df_final_clean.astype(str)
    df_as_list = df_final_clean.values.tolist()

    # -------------------------
    # 6. Guardar los Resultados
    # -------------------------
    print("📤 Subiendo a Google Sheets (Historial)...")
    creds_gspread = ServiceAccountCredentials.from_service_account_info(
        SERVICE_ACCOUNT_INFO, scopes=["https://www.googleapis.com/auth/spreadsheets"]
    )
    client = gspread.authorize(creds_gspread)
    
    spreadsheet = client.open_by_key(SPREADSHEET_DESTINO_ID)
    worksheet_merge = spreadsheet.worksheet("Historial")

    last_row = len(worksheet_merge.col_values(1))
    
    if last_row == 0:
        worksheet_merge.update(values=[df_final_clean.columns.tolist()] + df_as_list, range_name="A1")
    else:
        start_row = last_row + 1
        if start_row + len(df_as_list) > worksheet_merge.row_count:
            print("⚠️ Aumentando filas automáticas en el sheet...")
            new_rows_needed = start_row + len(df_as_list) + 1000 - worksheet_merge.row_count
            worksheet_merge.add_rows(new_rows_needed)
        worksheet_merge.update(values=df_as_list, range_name=f"A{start_row}")
        
    print("✅ ¡Datos procesados dinámicamente y guardados correctamente en Google Sheets!")


if __name__ == "__main__":
    main()
