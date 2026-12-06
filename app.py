import streamlit as st
import zipfile, re, io
import pandas as pd
from datetime import datetime

st.title("Control de Muestras - Tramos")

uploaded = st.file_uploader("Sube el ZIP de WhatsApp", type="zip")

def parse_mensaje(texto):
    t = " " + texto.lower() + " "
    # TRAMO: 1er tramo, 3er tramo, 4to tramo, Tramo 8-11, Tramo 08-10
    tramo = "SIN TRAMO"
    m = re.search(r'(\d+)\s*(?:er|do|to|°)?\s*tramo', t)
    if m:
        tramo = f"T{m.group(1)}"
    else:
        m = re.search(r'tramo\s*(\d+)\s*[-–]\s*(\d+)', t)
        if m:
            tramo = f"T{m.group(1)}-{m.group(2)}"

    # ALTURA: numero antes de cm / cms
    altura = None
    m = re.search(r'(\d+[.,]\d+|\d+)\s*cms?\b', t)
    if m:
        altura = float(m.group(1).replace(",", "."))

    # TIPO
    tipo = "SIN TIPO"
    if "conc" in t:
        tipo = "Concentrado final"
    elif "rlv" in t or "relave" in t:
        tipo = "Relave final"

    # TURNO / EQUIPO
    equipo = "SIN EQUIPO"
    if " td " in t or " t/d" in t:
        equipo = "TD - Turno Dia"
    elif " tn " in t or " t/n" in t:
        equipo = "TN - Turno Noche"

    # FECHA dentro del mensaje: 05-12, 05/12/26
    fecha_msg = ""
    m = re.search(r'(\d{1,2})[-/](\d{1,2})(?:[-/](\d{2,4}))?', t)
    if m:
        d, mo = m.group(1), m.group(2)
        fecha_msg = f"{int(d):02d}/{int(mo):02d}"

    # HORA TRAMO: 17:00 a 20:00, 02:00/05:00
    hora_tramo = ""
    m = re.search(r'(\d{1,2}:\d{2})\s*(?:a|/|-)\s*(\d{1,2}:\d{2})', t)
    if m:
        hora_tramo = f"{m.group(1)} - {m.group(2)}"

    return tramo, altura, tipo, equipo, fecha_msg, hora_tramo

if uploaded:
    with zipfile.ZipFile(uploaded) as z:
        nombres = z.namelist()
        chat_file = [n for n in nombres if n.endswith("_chat.txt") or n.endswith("chat.txt")]
        mensajes = []
        if chat_file:
            txt = z.read(chat_file[0]).decode("utf-8", errors="ignore")
            patron = re.compile(r'(\d{1,2}/\d{1,2}/\d{2,4}),\s*(\d{1,2}:\d{2})\s*-\s*[^:]+:\s*(.*)')
            for linea in txt.splitlines():
                mm = patron.match(linea)
                if mm:
                    mensajes.append(mm.groups())

        imagenes = [n for n in nombres if n.lower().endswith((".jpg",".jpeg",".png",".heic"))]
        filas = []
        for idx, img in enumerate(imagenes):
            nombre_base = img.split("/")[-1].lower()
            fecha, hora, mensaje = "", "", ""
            if idx < len(mensajes):
                fecha, hora, mensaje = mensajes[idx]
            tramo, altura, tipo, equipo, fecha_msg, hora_tramo = parse_mensaje(mensaje)
            # Si el mensaje trae fecha, usar esa
            if fecha_msg:
                fecha = fecha_msg
            filas.append({
                "FECHA": fecha,
                "HORA MENSAJE": hora,
                "HORA TRAMO": hora_tramo,
                "TRAMO": tramo,
                "TIPO": tipo,
                "ALTURA_CM": altura,
                "EQUIPO / TURNO": equipo,
                "MENSAJE": mensaje,
                "FOTO": nombre_base
            })
        df = pd.DataFrame(filas)
        st.success(f"Se encontraron {len(df)} muestras")
        st.dataframe(df, use_container_width=True)
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Muestras")
        st.download_button("📥 Descargar Excel", data=buffer.getvalue(), file_name="control_muestras.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
