import streamlit as st
import zipfile, re, io
import pandas as pd

st.title("Control de Muestras - Tramos")

uploaded = st.file_uploader("Sube el ZIP de WhatsApp", type="zip")

# Mensajes del sistema que NO hay que pegar al mensaje anterior
SISTEMA = ["añadió", "eliminó", "salió", "cambió tu código", "creó el grupo", "cambió el nombre", "cambió la foto", "te añadió", "se unió"]

def parse_mensaje(texto):
    t = " " + texto.lower() + " "
    t = t.replace("c final", "conc").replace("cfinal", "conc")
    # --- TIPO ---
    tipo = "SIN TIPO"
    if "conc" in t:
        tipo = "Concentrado final"
    elif "rlv" in t or "relave" in t:
        tipo = "Relave final"
    elif "rougher" in t or "aliment" in t or "alim" in t:
        tipo = "Alimentacion Rougher"
    # --- EQUIPO / TURNO: T/D, T/N, TD, TN ---
    equipo = "SIN EQUIPO"
    if re.search(r'\bt\s*/\s*d\b', t) or " td " in t or "td " in t:
        equipo = "TD - Turno Dia"
    elif re.search(r'\bt\s*/\s*n\b', t) or " tn " in t:
        equipo = "TN - Turno Noche"
    # --- HORA TRAMO: busca 08:00-11:00 aunque no diga 'tramo' ---
    hora_tramo = ""
    m = re.search(r'(\d{1,2}:\d{2})\s*(?:a|/|-)\s*(\d{1,2}:\d{2})', t)
    if m:
        hora_tramo = f"{m.group(1)} - {m.group(2)}"
    # --- TRAMO ---
    tramo = "SIN TRAMO"
    m1 = re.search(r'(\d+)\s*(?:er|do|to|rto|°)?\s*tramo', t)
    if m1:
        tramo = f"T{m1.group(1)}"
    elif "primer tramo" in t:
        tramo = "T1"
    elif hora_tramo:
        # Si hay hora 08:00-11:00, ese es el tramo
        tramo = f"T{hora_tramo.replace(' - ', '-').replace(':00','')}"
    else:
        m2 = re.search(r'tramo\s*\(?(\d{1,2})\s*[-–]\s*(\d{1,2})\)?', t)
        if m2:
            tramo = f"T{m2.group(1)}-{m2.group(2)}"
            hora_tramo = f"{m2.group(1)}:00 - {m2.group(2)}:00"
        else:
            m3 = re.search(r'\b(\d{1,2})\s*[-–]\s*(\d{1,2})\b', t)
            if m3 and tipo != "SIN TIPO":
                # Ej: "14-17, 7,5 cm rlv"
                tramo = f"T{m3.group(1)}-{m3.group(2)}"
                hora_tramo = f"{m3.group(1)}:00 - {m3.group(2)}:00"
    # --- ALTURA ---
    altura = None
    m = re.search(r'(\d+[.,]\d+|\d+)\s*cms?\b', t)
    if m:
        altura = float(m.group(1).replace(",", "."))
    else:
        # Sin 'cm': "7,2 conc" o "6.5" al final
        m = re.search(r'(\d+[.,]\d+)\s*(?:conc|rlv|relave|rougher|alim)', t)
        if m:
            altura = float(m.group(1).replace(",", "."))
        else:
            m = re.search(r'(?:conc|rlv|relave|rougher|alim)[^\d]*(\d+[.,]\d+|\d+)', t)
            if m and "tramo" not in t.split(m.group(0))[0][-10:]:
                # Evita tomar el numero del tramo, solo si viene despues del tipo
                try:
                    altura = float(m.group(1).replace(",", "."))
                except:
                    pass
    return tramo, altura, tipo, equipo, hora_tramo

if uploaded:
    with zipfile.ZipFile(uploaded) as z:
        nombres = z.namelist()
        chat_file = [n for n in nombres if "chat" in n.lower() and n.lower().endswith(".txt")]
        if not chat_file:
            st.error("El ZIP no trae _chat.txt")
            st.stop()
        txt = z.read(chat_file[0]).decode("utf-8", errors="ignore")
        txt = txt.replace("\u200e", "").replace("\u202f", " ")
        patron = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4}),\s*(\d{1,2}:\d{2})\s*-\s*(.*?):\s*(.*)$")
        mensajes = []
        for linea in txt.splitlines():
            linea = linea.strip()
            if not linea:
                continue
            # Si es mensaje de sistema, no lo pegues al anterior
            if any(s in linea.lower() for s in SISTEMA) and ":" not in linea.split(" - ",1)[-1].split(":",1)[0][:30]:
                continue
            mm = patron.match(linea)
            if mm:
                fecha, hora, autor, texto = mm.groups()
                # Ignorar mensajes de sistema que sí tienen formato
                if any(s in texto.lower() for s in SISTEMA):
                    continue
                mensajes.append({"fecha": fecha, "hora": hora, "autor": autor, "texto": texto})
            elif mensajes:
                if any(s in linea.lower() for s in SISTEMA):
                    continue
                mensajes[-1]["texto"] += " " + linea

        filas = []
        for m in mensajes:
            mf = re.search(r'(IMG-[\w\-]+\.(?:jpg|jpeg|png))', m["texto"], re.I)
            if not mf:
                continue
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
                "FOTO": mf.group(1),
                "AUTOR": m["autor"]
            })
        if not filas:
            st.warning("No encontré fotos.")
        else:
            df = pd.DataFrame(filas)
            st.success(f"Se encontraron {len(df)} muestras | SIN TRAMO: {(df['TRAMO']=='SIN TRAMO').sum()} | Sin altura: {df['ALTURA_CM'].isna().sum()}")
            st.dataframe(df, use_container_width=True)
            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Muestras")
            st.download_button("📥 Descargar Excel", data=buffer.getvalue(), file_name="control_muestras.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
