import streamlit as st
import zipfile, os, re, tempfile, shutil
from datetime import datetime, timedelta, date
import pandas as pd
from PIL import Image
import pytesseract

st.set_page_config(page_title="Control Muestras - Cutter", layout="wide")
st.title("📸 Control Muestras - Cutter / Rougher / Conos")

# ---------- NORMALIZAR ----------
def normalizar_texto(s: str):
    if not s:
        return ""
    s = s.lower()
    s = s.replace("á","a").replace("é","e").replace("í","i").replace("ó","o").replace("ú","u")
    s = s.replace("ñ","n")
    return s

# ---------- EQUIPO ----------
def extraer_equipo(texto, nombre_archivo=""):
    t = normalizar_texto(texto + " " + nombre_archivo)

    # ROUGHER - tambien se anota como Alimentacion / Alim
    if any(x in t for x in ["rougher", "alimentacion", "alimentación", "alim", "aliment"]):
        return "ROUGHER"

    # CONCENTRADO FINAL
    if any(x in t for x in ["concentrado final", "conc final", "concentrado", "conc. final", "final"]):
        return "CONCENTRADO FINAL"

    # RELAVE FINAL
    if any(x in t for x in ["relave final", "relave", "relaves", "rlv"]):
        return "RELAVE FINAL"

    # CUMO
    if any(x in t for x in ["cumo", "cu-mo", "cu mo", "cu/mo"]):
        return "CUMO"

    # MOLY - Mo.. / Molibdeno / Mo
    if any(x in t for x in ["moly", "molibdeno", "molib", " mo ", " mo..", "mo.."]):
        return "MOLY"

    # CUTTER - si lo usas, si no lo usas lo puedes borrar
    if "cutter" in t:
        return "CUTTER"

    return "SIN EQUIPO"

# ---------- ALTURA / PROFUNDIDAD ----------
def extraer_altura(texto_msg: str, texto_ocr: str):
    for txt in [texto_msg, texto_ocr]:
        t = normalizar_texto(txt)
        # busca 10 cm, 10cm, 1.5 m, etc
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(cm|centimetros|m|mts|metros)", t)
        if m:
            val = float(m.group(1).replace(",","."))
            unidad = m.group(2)
            if unidad.startswith("m") and unidad != "cm" and "cm" not in unidad:
                # si es metros, pasar a cm
                if val < 10:
                    return f"{val} m"
            return f"{int(val) if val==int(val) else val} cm"
    return None
# ---------- TRAMO ----------
def extraer_tramo(texto_msg: str, hora_final: str):
    t = normalizar_texto(texto_msg)
    # 1. Si el operador escribio el tramo, ese manda
    m = re.search(r"(\d{1,2}):(\d{2})\s*(?:a|/|-)\s*(\d{1,2}):(\d{2})", t)
    if m:
        h1 = int(m.group(1)); h2 = int(m.group(3))
        mt = re.search(r"(\d)\s*(?:er|do|to|ro|rto|°)", t)
        num = mt.group(1) if mt else "?"
        return f"TRAMO T{num} ({h1:02d}:00-{h2:02d}:00) - SEGUN MENSAJE"
    m = re.search(r"(\d)\s*(?:er|do|to|ro|rto|°)?\s*(?:tramo|corte)", t)
    if m:
        return f"TRAMO T{m.group(1)} - SEGUN MENSAJE"
    m = re.search(r"tramo\s+(\d{1,2})\s*-\s*(\d{1,2})", t)
    if m:
        return f"TRAMO MENSAJE ({int(m.group(1)):02d}:00-{int(m.group(2)):02d}:00)"

    # 2. Si no viene en el mensaje, por hora de la foto
    # Tramos fijos desde las 08:00, cada 3 horas
    # T1 08-11, T2 11-14, T3 14-17, T4 17-20, T5 20-23, T6 23-02, T7 02-05, T8 05-08
    try:
        hh = int(hora_final.split(":")[0]); mm = int(hora_final.split(":")[1])
    except:
        hh, mm = 12, 0
    minutos = hh*60+mm

    # Si hay detencion, NO se considera tolerancia
    hay_detencion = ("deten" in t or "parada" in t or "parado" in t or "detenido" in t)
    if hay_detencion:
        minutos_calc = minutos
    else:
        # Tolerancia de 45 min por sobre el termino del tramo
        # Tramo 08:00-11:00, foto hasta 11:45 sigue siendo T1
        minutos_calc = (minutos - 45) % 1440

    desde_08 = (minutos_calc - 480) % 1440
    bloque = desde_08 // 180
    inicio = (480 + bloque * 180) % 1440
    fin = (inicio + 180) % 1440
    num_tramo = bloque + 1
    return f"TRAMO T{num_tramo} ({inicio//60:02d}:00-{fin//60:02d}:00) - POR HORA FOTO"

# ---------- FECHA / HORA POR OCR ----------
def extraer_fecha_hora_ocr(img_path):
    try:
        img = Image.open(img_path)
        # Recorta parte superior donde suele estar la hora de la camara
        w, h = img.size
        crop = img.crop((0, 0, w, int(h*0.15)))
        texto = pytesseract.image_to_string(crop, config="--psm 6")
        # Buscar fecha dd/mm/aaaa y hora hh:mm
        m_fecha = re.search(r"(\d{2}/\d{2}/\d{4})", texto)
        m_hora = re.search(r"(\d{1,2}:\d{2})", texto)
        return m_fecha.group(1) if m_fecha else None, m_hora.group(1) if m_hora else None, texto
    except Exception as e:
        return None, None, ""
# ---------- PROCESAR ZIP ----------
def procesar_zip(zip_path, filtro_equipo, filtro_turno, debe_detener=None, progreso=None):
    tmpdir = tempfile.mkdtemp()
    with zipfile.ZipFile(zip_path, 'r') as z:
        z.extractall(tmpdir)

    # Buscar _chat.txt
    txts = []
    for root, _, files in os.walk(tmpdir):
        for f in files:
            if f.lower().endswith(".txt"):
                txts.append(os.path.join(root, f))

    mensajes = {}
    lista_mensajes_orden = []
    if txts:
        with open(txts[0], 'r', encoding='utf-8', errors='ignore') as fh:
            contenido = fh.read()
        partes = re.split(r"\[(\d{2}/\d{2}/\d{4}),\s*(\d{2}:\d{2}):\d{2}\]\s*([^:]+):\s*", contenido)
        for i in range(1, len(partes), 4):
            if i+3 >= len(partes):
                break
            fecha_msg = partes[i]
            hora_msg = partes[i+1]
            autor = partes[i+2].strip()
            msg = partes[i+3].strip()
            lista_mensajes_orden.append((msg, fecha_msg, hora_msg, autor))
            m_img = re.search(r"(IMG-\d+-WA\d+\.jpg)", msg, re.I)
            if m_img:
                mensajes[m_img.group(1)] = (msg, fecha_msg, hora_msg, autor)

    resultados = []
    logs = []
    for root, _, files in os.walk(tmpdir):
        for f in sorted(files):
            # --- BOTON DETENER ---
            if debe_detener and debe_detener():
                logs.append(f"⛔ PROCESO DETENIDO POR USUARIO - Se guardan {len(resultados)} registros procesados")
                shutil.rmtree(tmpdir, ignore_errors=True)
                return pd.DataFrame(resultados), logs, True

            if not f.lower().endswith((".jpg", ".jpeg", ".png")):
                continue

            ruta = os.path.join(root, f)

            # Buscar mensaje por nombre exacto
            texto_msg = ""
            fecha_msg = None
            hora_fallback = None
            operador = ""
            if f in mensajes:
                texto_msg, fecha_msg, hora_fallback, operador = mensajes[f]
            else:
                for k, (msg_completo, fm, hm, aut) in mensajes.items():
                    if f in msg_completo:
                        texto_msg, fecha_msg, hora_fallback, operador = msg_completo, fm, hm, aut
                        break
                if not texto_msg:
                    for idx, (msg_completo, fm, hm, aut) in enumerate(lista_mensajes_orden):
                        if f in msg_completo:
                            if idx+1 < len(lista_mensajes_orden):
                                siguiente = lista_mensajes_orden[idx+1][0]
                                if "IMG-" not in siguiente and ".jpg" not in siguiente:
                                    texto_msg = msg_completo + " " + siguiente
                                    fecha_msg, hora_fallback, operador = fm, hm, aut
                                else:
                                    texto_msg, fecha_msg, hora_fallback, operador = msg_completo, fm, hm, aut
                            break
            if not texto_msg:
                texto_msg = f

            equipo = extraer_equipo(texto_msg, f)
            if filtro_equipo != "TODOS" and equipo != filtro_equipo:
                logs.append(f"SALTADO {f} -> {equipo} no es {filtro_equipo}")
                continue

            fecha_ocr, hora_ocr, texto_ocr = extraer_fecha_hora_ocr(ruta)
            fecha_final = fecha_msg if fecha_msg else (fecha_ocr if fecha_ocr else "SIN FECHA")
            hora_final = hora_fallback if hora_fallback else (hora_ocr if hora_ocr else "12:00")

            # Turno: A 08-20, B 20-08
            try:
                hh_turno = int(str(hora_final).split(":")[0])
                turno = "TURNO A" if 8 <= hh_turno < 20 else "TURNO B"
            except:
                turno = "TURNO ?"
            if filtro_turno != "TODOS" and turno != filtro_turno:
                logs.append(f"SALTADO {f} -> {turno} no es {filtro_turno}")
                continue

            altura = extraer_altura(texto_msg, texto_ocr)
            tramo = extraer_tramo(texto_msg, str(hora_final))

            # Deteccion
            t_det = normalizar_texto(texto_msg)
            hay_detencion = ("deten" in t_det or "parada" in t_det or "parado" in t_det or "detenido" in t_det)
            obs = [turno, tramo]
            if hay_detencion:
                obs.append("MUESTRA CON DETENCION - SIN TOLERANCIA")
            if not altura:
                obs.append("SIN ALTURA EN MENSAJE")

            resultados.append({
                "FECHA": fecha_final,
                "HORA": hora_final,
                "OPERADOR": operador,
                "EQUIPO": equipo,
                "ALTURA / PROFUNDIDAD": altura if altura else "None",
                "TRAMO": tramo,
                "ARCHIVO": f,
                "MENSAJE": texto_msg[:200],
                "OBSERVACION": " | ".join(obs)
            })
            logs.append(f"OK {f} -> {fecha_final} {hora_final} {equipo} {altura} | {tramo}")

            if progreso:
                progreso(len(resultados))

    # ESTO VA CON 4 ESPACIOS, FUERA DE LOS FOR
    shutil.rmtree(tmpdir, ignore_errors=True)
    return pd.DataFrame(resultados), logs, False


# ---------- UI CON DETENER ----------
if "detener" not in st.session_state:
    st.session_state.detener = False
if "df_parcial" not in st.session_state:
    st.session_state.df_parcial = None
if "logs_parcial" not in st.session_state:
    st.session_state.logs_parcial = []

col1, col2, col3 = st.columns(3)
with col1:
    filtro_equipo = st.selectbox("Equipo", ["TODOS", "ROUGHER", "CONCENTRADO FINAL", "RELAVE FINAL", "CUMO", "MOLY", "CUTTER"])
with col2:
    filtro_turno = st.selectbox("Turno", ["TODOS","TURNO A","TURNO B"])
with col3:
    fecha_filtro = st.date_input("Filtrar por fecha (opcional)", value=None)

archivo_zip = st.file_uploader("Sube el ZIP de WhatsApp (_chat.txt + fotos)", type=["zip"])

def pedir_detener():
    st.session_state.detener = True

col_btn1, col_btn2, col_btn3 = st.columns(3)
with col_btn1:
    btn_procesar = st.button("▶️ PROCESAR")
with col_btn2:
    btn_detener = st.button("⛔ DETENER PROCESO", on_click=pedir_detener, type="primary")
with col_btn3:
    btn_guardar = st.button("💾 GUARDAR LO PROCESADO")

if btn_procesar and archivo_zip:
    st.session_state.detener = False
    texto_estado = st.empty()
    with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
        tmp.write(archivo_zip.read())
        tmp_path = tmp.name

    def debe_detener():
        return st.session_state.detener

    def actualizar_progreso(n):
        texto_estado.text(f"Procesadas: {n} fotos...")

    with st.spinner("Procesando... puedes apretar DETENER en cualquier momento"):
        # AQUI ESTA EL CAMBIO: ahora son 3 valores, no 2
        df, logs, detenido = procesar_zip(
            tmp_path,
            filtro_equipo,
            filtro_turno,
            debe_detener=debe_detener,
            progreso=actualizar_progreso
        )
        os.unlink(tmp_path)

    st.session_state.df_parcial = df
    st.session_state.logs_parcial = logs
    if detenido:
        st.warning(f"⛔ Proceso detenido. Se guardaron {len(df)} registros procesados.")
    else:
        st.success(f"✅ Proceso completo: {len(df)} registros")

# Mostrar lo procesado, aunque se haya detenido
if st.session_state.df_parcial is not None:
    df_mostrar = st.session_state.df_parcial
    if fecha_filtro and not df_mostrar.empty:
        fecha_str = fecha_filtro.strftime("%d/%m/%Y")
        df_mostrar = df_mostrar[df_mostrar["FECHA"] == fecha_str]

    st.subheader(f"Resultados: {len(df_mostrar)} registros")
    st.dataframe(df_mostrar, use_container_width=True)

    from io import BytesIO
    buf = BytesIO()
    df_mostrar.to_excel(buf, index=False, engine="openpyxl")
    st.download_button(
        "⬇️ Descargar Excel de lo procesado",
        buf.getvalue(),
        "muestras_procesadas.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    with st.expander("Ver log"):
        for l in st.session_state.get("logs_parcial", []):
            st.text(l)