import streamlit as st
import zipfile, re, io
import pandas as pd

st.title("Control de Muestras - Tramos")

uploaded = st.file_uploader("Sube el ZIP de WhatsApp", type="zip")

def parse_mensaje(texto):
    t = " " + texto.lower() + " "
    t = t.replace("c final", "conc").replace("cfinal", "conc")
    # TRAMO: 1er, 2do, 3er, 4to, 4rto, 1 tramo, primer tramo, tramo 8-11
    tramo = "SIN TRAMO"
    m = re.search(r'(\d+)\s*(?:er|do|to|rto|°)?\s*tramo', t)
    if m:
        tramo = f"T{m.group(1)}"
    elif "primer tramo" in t:
        tramo = "T1"
    else:
        m = re.search(r'tramo\s*\(?(\d{1,2})\s*[-–]\s*(\d{1,2})\)?', t)
        if m:
            tramo = f"T{m.group(1)}-{m.group(2)}"
        else:
            m = re.search(r'(\d+)\s+tramo\b', t)
            if m:
                tramo = f"T{m.group(1)}"

    # ALTURA: numero antes de cm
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
    elif "rougher" in t or "aliment" in t or "alim" in t:
        tipo = "Alimentacion Rougher"

    # TURNO
    equipo = "SIN EQUIPO"
    if re.search(r'\btd\b', t):
        equipo = "TD - Turno Dia"
    elif re.search(r'\btn\b', t):
        equipo = "TN - Turno Noche"

    # HORA TRAMO: 17:00 a 20:00 / 17:00-20:00 / Tramo 8-11
    hora_tramo = ""
    m = re.search(r'(\d{1,2}:\d{2})\s*(?:a|/|-)\s*(\d{1,2}:\d{2})', t)
    if m:
        hora_tramo = f"{m.group(1)} - {m.group(2)}"
    else:
        m = re.search(r'tramo\s*\(?(\d{1,2})\s*[-–]\s*(\d{1,2})\)?', t)
        if m:
            hora_tramo = f"{m.group(1)}:00 - {m.group(2)}:00"

    return tramo, altura, tipo, equipo, hora_tramo

if uploaded:
    with zipfile.ZipFile(uploaded) as z:
        nombres = z.namelist()
        chat_file = [n for n in nombres if "chat" in n.lower() and n.lower().endswith(".txt")]
        if not chat_file:
            st.error("El ZIP no trae _chat.txt")
            st.stop()
        txt = z.read(chat_file[0]).decode("utf-8", errors="ignore")
        txt = txt.replace("\\u200e", "").replace("\u200e", "").replace("\\u202f", " ").replace("\u202f", " ")

        # 1. Armar mensajes: línea con fecha = mensaje nuevo, línea sin fecha = sigue el anterior
        patron = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4}),\s*(\d{1,2}:\d{2})\s*-\s*(.*?):\s*(.*)$")
        mensajes = []
        for linea in txt.splitlines():
            linea = linea.strip()
            if not linea:
                continue
            mm = patron.match(linea)
            if mm:
                fecha, hora, autor, texto = mm.groups()
                mensajes.append({"fecha": fecha, "hora": hora, "autor": autor, "texto": texto})
            elif mensajes:
                mensajes[-1]["texto"] += " " + linea

        # 2. Solo mensajes con foto
        filas = []
        for m in mensajes:
            mf = re.search(r'(IMG-[\w\-]+\.(?:jpg|jpeg|png))', m["texto"], re.I)
            if not mf:
                continue
            foto = mf.group(1)
            tramo, altura, tipo, equipo, hora_tramo = parse_mensaje(m["texto"])
            filas.append({
                "FECHA": m["fecha"],
                "HORA MENSAJE": m["hora"],
                "HORA TRAMO": hora_tramo,
                "TRAMO": tramo,
                "TIPO": tipo,
                "ALTURA_CM": altura,
                "EQUIPO / TURNO": equipo,
                "MENSAJE": m["texto"],
                "FOTO": foto,
                "AUTOR": m["autor"]
            })

        if not filas:
            st.warning("No encontré fotos con texto.")
        else:
            df = pd.DataFrame(filas)
            st.success(f"Se encontraron {len(df)} muestras")
            st.dataframe(df, use_container_width=True)
            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Muestras")
            st.download_button("📥 Descargar Excel", data=buffer.getvalue(), file_name="control_muestras.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
