import streamlit as st
import zipfile, re, io
import pandas as pd
from PIL import Image
from PIL.ExifTags import TAGS

st.title("Control de Muestras - Tramos")
uploaded = st.file_uploader("Sube el ZIP de WhatsApp", type="zip")

def hora_exif(data_bytes):
    # Saca hora real de la foto desde EXIF
    try:
        img = Image.open(io.BytesIO(data_bytes))
        exif = img._getexif()
        if exif:
            for tag_id, val in exif.items():
                tag = TAGS.get(tag_id, tag_id)
                if tag in ("DateTimeOriginal", "DateTime"):
                    # Formato: 2026:12:05 19:47:12
                    return str(val).replace(":", "/", 2).split(" ")[0], str(val).split(" ")[1][:5]
    except:
        pass
    return None, None

def parse_mensaje(texto):
    t = " " + texto.lower() + " "
    t = t.replace("c final", "conc")
    tipo = "SIN TIPO"
    if "conc" in t: tipo = "Concentrado final"
    elif "rlv" in t or "relave" in t: tipo = "Relave final"
    elif "rougher" in t or "aliment" in t or "alim" in t: tipo = "Alimentacion Rougher"

    tramo = "SIN TRAMO"
    m1 = re.search(r'(\d+)\s*(?:er|do|to|rto|°)?\s*tramo', t)
    if m1: tramo = f"T{m1.group(1)}"
    elif "primer tramo" in t: tramo = "T1"
    else:
        m2 = re.search(r'tramo\s*\(?(\d{1,2})\s*[-–]\s*(\d{1,2})\)?', t)
        if m2: tramo = f"T{m2.group(1)}-{m2.group(2)}"

    altura = None
    m = re.search(r'(\d+[.,]\d+|\d+)\s*cms?\b', t)
    if m: altura = float(m.group(1).replace(",", "."))
    else:
        m = re.search(r'(\d+[.,]\d+)\s*(?:conc|rlv|relave|rougher|alim)', t)
        if m: altura = float(m.group(1).replace(",", "."))

    equipo = "SIN EQUIPO"
    if re.search(r'\bt\s*/\s*d\b', t) or re.search(r'\btd\b', t): equipo = "TD - Turno Dia"
    elif re.search(r'\bt\s*/\s*n\b', t) or re.search(r'\btn\b', t): equipo = "TN - Turno Noche"
    return tramo, altura, tipo, equipo

if uploaded:
    with zipfile.ZipFile(uploaded) as z:
        nombres = z.namelist()
        chat_file = [n for n in nombres if "chat" in n.lower() and n.lower().endswith(".txt")][0]
        txt = z.read(chat_file[0]).decode("utf-8", errors="ignore").replace("\u200e","").replace("\u202f"," ")
        patron = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4}),\s*(\d{1,2}:\d{2})\s*-\s*(.*?):\s*(.*)$")
        mensajes = []
        for linea in txt.splitlines():
            linea = linea.strip()
            if not linea: continue
            mm = patron.match(linea)
            if mm:
                fecha, hora, autor, texto = mm.groups()
                if any(s in texto.lower() for s in ["añadió","eliminó","salió","cambió","creó el grupo"]): continue
                mensajes.append({"fecha": fecha, "hora": hora, "autor": autor, "texto": texto})
            elif mensajes:
                mensajes[-1]["texto"] += " " + linea

        # Mapa foto -> bytes para EXIF
        mapa_fotos = {n.split("/")[-1]: n for n in nombres if n.lower().endswith((".jpg",".jpeg",".png"))}

        filas = []
        for m in mensajes:
            mf = re.search(r'(IMG-[\w\-]+\.(?:jpg|jpeg|png))', m["texto"], re.I)
            if not mf: continue
            foto_nombre = mf.group(1)
            tramo, altura, tipo, equipo = parse_mensaje(m["texto"])

            # HORA RETIRO = desde la imagen (EXIF), si no hay, hora del mensaje
            hora_retiro = m["hora"]
            fecha_retiro = m["fecha"]
            origen_hora = "Hora mensaje WhatsApp"
            if foto_nombre in mapa_fotos:
                try:
                    data = z.read(mapa_fotos[foto_nombre])
                    f_exif, h_exif = hora_exif(data)
                    if h_exif:
                        hora_retiro = h_exif
                        if f_exif: fecha_retiro = f_exif
                        origen_hora = "EXIF foto"
                except: pass

            # Si no escribió turno, inferir por HORA RETIRO
            if equipo == "SIN EQUIPO":
                try:
                    h = int(hora_retiro.split(":")[0])
                    if 8 <= h < 20: equipo = "TD - Turno Dia (inferido por hora retiro)"
                    else: equipo = "TN - Turno Noche (inferido por hora retiro)"
                except: pass

            filas.append({
                "FECHA RETIRO": fecha_retiro,
                "HORA RETIRO": hora_retiro,
                "ORIGEN HORA": origen_hora,
                "TRAMO": tramo,
                "TIPO": tipo,
                "ALTURA_CM": altura,
                "EQUIPO / TURNO": equipo,
                "MENSAJE": m["texto"],
                "FOTO": foto_nombre,
                "AUTOR": m["autor"]
            })
        df = pd.DataFrame(filas)
        st.success(f"Muestras: {len(df)}")
        st.dataframe(df, use_container_width=True)
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Muestras")
        st.download_button("📥 Descargar Excel", data=buffer.getvalue(), file_name="control_muestras.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
