import streamlit as st, zipfile
st.title("Diagnóstico")
f = st.file_uploader("Sube ZIP", type="zip")
if f:
    with zipfile.ZipFile(f) as z:
        st.write(z.namelist()[:10])
        chat = [n for n in z.namelist() if "chat" in n.lower()][0]
        txt = z.read(chat).decode("utf-8", errors="ignore")
        lineas = txt.splitlines()
        st.write(f"Total líneas: {len(lineas)}")
        for l in lineas[:20]:
            st.text(repr(l))
