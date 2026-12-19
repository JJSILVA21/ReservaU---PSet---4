import uuid
import streamlit as st

from cliente import ClienteReservaU, ErrorAPI

st.set_page_config(page_title="ReservaU", layout="wide")

cliente = ClienteReservaU()

if "idemp_reserva" not in st.session_state:
    st.session_state["idemp_reserva"] = str(uuid.uuid4())
if "idemp_pago" not in st.session_state:
    st.session_state["idemp_pago"] = str(uuid.uuid4())


def manejar_error(error: ErrorAPI):
    if error.codigo == 409:
        st.warning(f"Conflicto de negocio (409): {error.mensaje}")
    elif error.codigo == 422:
        st.error(f"Datos inválidos (422): {error.mensaje}")
    elif error.codigo == 403:
        st.error(f"Permiso denegado (403): {error.mensaje}")
    elif error.codigo == 404:
        st.info(f"No encontrado (404): {error.mensaje}")
    else:
        st.error(f"Error ({error.codigo}): {error.mensaje}")


def ejecutar(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ErrorAPI as err:
        manejar_error(err)
        return None


st.sidebar.title("ReservaU")
st.sidebar.write(f"API: `{cliente.base_url}`")

usuarios_base = ["ana", "luis", "carlos", "admin"]
usuario_seleccionado = st.sidebar.selectbox("Usuario", usuarios_base)
rol_seleccionado = st.sidebar.selectbox(
    "Rol",
    ["estudiante", "capitan", "administrador"],
)

if st.sidebar.button("Generar nuevas claves de idempotencia"):
    st.session_state["idemp_reserva"] = str(uuid.uuid4())
    st.session_state["idemp_pago"] = str(uuid.uuid4())
    st.sidebar.success("Claves renovadas.")

st.title("ReservaU - Gestión de Espacios")

tabs = st.tabs([
    "Disponibilidad",
    "Reservar",
    "Mis reservas",
    "Pagos",
    "Espera y ofertas",
    "Recurrentes",
    "Bloqueos",
])

with tabs[0]:
    st.subheader("Consultar disponibilidad")
    with st.form("form_disponibilidad"):
        nodo = st.text_input("Nodo o recurso (ej. campus, sede, cancha-1)", value="campus")
        fecha = st.text_input("Fecha (YYYY-MM-DD)", value="2026-12-20")
        inicio = st.text_input("Hora inicio (HH:MM)", value="10:00")
        duracion = st.number_input("Duración (min)", min_value=15, step=15, value=60)
        enviar = st.form_submit_button("Buscar")
    if enviar:
        res = ejecutar(cliente.buscar_disponibilidad, nodo, fecha, inicio, int(duracion))
        if res is not None:
            st.json(res)

with tabs[1]:
    st.subheader("Crear reserva")
    st.caption(f"Idempotency-Key actual: `{st.session_state['idemp_reserva']}`")
    with st.form("form_reserva"):
        recurso = st.text_input("ID del recurso", value="cancha-1")
        fecha = st.text_input("Fecha (YYYY-MM-DD)", value="2026-12-20", key="res_fecha")
        inicio = st.text_input("Hora inicio (HH:MM)", value="10:00", key="res_inicio")
        duracion = st.number_input("Duración (min)", min_value=15, step=15, value=60, key="res_dur")
        col1, col2 = st.columns(2)
        with col1:
            enviar = st.form_submit_button("Reservar")
        with col2:
            nueva_clave = st.form_submit_button("Nueva solicitud (cambiar clave)")
    if nueva_clave:
        st.session_state["idemp_reserva"] = str(uuid.uuid4())
        st.info("Se generó una nueva Idempotency-Key para la próxima reserva.")
    if enviar:
        res = ejecutar(
            cliente.reservar,
            usuario_seleccionado,
            recurso,
            fecha,
            inicio,
            int(duracion),
            rol_seleccionado,
            st.session_state["idemp_reserva"],
        )
        if res is not None:
            st.success("Reserva procesada.")
            st.json(res)
            st.session_state["idemp_reserva"] = str(uuid.uuid4())
with tabs[2]:
    st.subheader("Mis reservas")
    if st.button("Actualizar mis reservas"):
        res = ejecutar(cliente.mis_reservas, usuario_seleccionado)
        if res is not None:
            st.json(res)

    st.divider()
    st.subheader("Consultar reserva por ID")
    with st.form("form_obtener"):
        rid_consulta = st.text_input("ID de reserva", value="R-1", key="get_rid")
        btn_get = st.form_submit_button("Consultar")
    if btn_get:
        res = ejecutar(cliente.obtener_reserva, rid_consulta)
        if res is not None:
            st.json(res)

    st.divider()
    st.subheader("Cancelar reserva")
    with st.form("form_cancelar"):
        rid_cancelar = st.text_input("ID de reserva a cancelar", value="R-1", key="can_rid")
        btn_can = st.form_submit_button("Cancelar")
    if btn_can:
        res = ejecutar(cliente.cancelar, rid_cancelar, usuario_seleccionado, rol_seleccionado)
        if res is not None:
            st.success("Cancelación procesada.")
            st.json(res)

with tabs[3]:
    st.subheader("Registrar pago")
    st.caption(f"Idempotency-Key actual: `{st.session_state['idemp_pago']}`")
    with st.form("form_pago"):
        rid_pago = st.text_input("ID de reserva", value="R-1", key="pago_rid")
        monto = st.number_input("Monto", min_value=0.0, step=1.0, value=5.0)
        col1, col2 = st.columns(2)
        with col1:
            enviar_pago = st.form_submit_button("Pagar")
        with col2:
            nueva_clave_pago = st.form_submit_button("Nuevo pago (cambiar clave)")
    if nueva_clave_pago:
        st.session_state["idemp_pago"] = str(uuid.uuid4())
        st.info("Se generó una nueva Idempotency-Key para el próximo pago.")
    if enviar_pago:
        res = ejecutar(cliente.pagar, rid_pago, float(monto), st.session_state["idemp_pago"])
        if res is not None:
            st.success("Pago procesado.")
            st.json(res)
            st.session_state["idemp_pago"] = str(uuid.uuid4())

with tabs[4]:
    st.subheader("Unirse a lista de espera")
    with st.form("form_espera"):
        esp_recurso = st.text_input("ID del recurso", value="cancha-1", key="esp_rec")
        esp_fecha = st.text_input("Fecha (YYYY-MM-DD)", value="2026-12-20", key="esp_fecha")
        esp_inicio = st.text_input("Hora inicio (HH:MM)", value="10:00", key="esp_inicio")
        esp_dur = st.number_input("Duración (min)", min_value=15, step=15, value=60, key="esp_dur")
        btn_esp = st.form_submit_button("Unirme a lista de espera")
    if btn_esp:
        res = ejecutar(
            cliente.esperar,
            usuario_seleccionado,
            esp_recurso,
            esp_fecha,
            esp_inicio,
            int(esp_dur),
            rol_seleccionado,
        )
        if res is not None:
            st.success("Registrado en lista de espera.")
            st.json(res)

    st.divider()
    st.subheader("Mis ofertas")
    if st.button("Ver ofertas"):
        res = ejecutar(cliente.ofertas, usuario_seleccionado)
        if res is not None:
            st.json(res)

    with st.form("form_aceptar"):
        oferta_id = st.text_input("ID de oferta", value="O-1")
        btn_acep = st.form_submit_button("Aceptar oferta")
    if btn_acep:
        res = ejecutar(cliente.aceptar_oferta, oferta_id, usuario_seleccionado)
        if res is not None:
            st.success("Oferta aceptada.")
            st.json(res)

with tabs[5]:
    st.subheader("Reserva recurrente (solo capitán)")
    with st.form("form_recurrente"):
        rec_recurso = st.text_input("ID de cancha", value="cancha-1", key="rec_rec")
        rec_fecha = st.text_input("Fecha inicial (YYYY-MM-DD)", value="2026-12-20", key="rec_fecha")
        rec_inicio = st.text_input("Hora inicio (HH:MM)", value="10:00", key="rec_inicio")
        rec_dur = st.number_input("Duración (min)", min_value=15, step=15, value=60, key="rec_dur")
        semanas = st.number_input("Semanas", min_value=1, step=1, value=2)
        equipo_txt = st.text_input("Equipo (IDs separados por coma)", value="")
        notas = st.text_input("Notas", value="")
        btn_rec = st.form_submit_button("Crear serie")
    if btn_rec:
        equipo = [x.strip() for x in equipo_txt.split(",") if x.strip()]
        res = ejecutar(
            cliente.recurrente,
            usuario_seleccionado,
            rec_recurso,
            rec_fecha,
            rec_inicio,
            int(rec_dur),
            int(semanas),
            equipo,
            notas,
            rol_seleccionado,
        )
        if res is not None:
            st.success("Serie recurrente creada.")
            st.json(res)

with tabs[6]:
    st.subheader("Bloqueo administrativo (solo administrador)")
    with st.form("form_bloqueo"):
        motivo = st.text_input("Motivo", value="Mantenimiento")
        blq_inicio = st.text_input("Hora inicio (HH:MM)", value="10:00", key="blq_inicio")
        blq_dur = st.number_input("Duración (min)", min_value=15, step=15, value=60, key="blq_dur")
        blq_recurso = st.text_input("ID de recurso destino", value="cancha-1", key="blq_rec")
        blq_fecha = st.text_input("Fecha destino (YYYY-MM-DD)", value="2026-12-20", key="blq_fecha")
        blq_equipo = st.text_input("Equipo (IDs separados por coma)", value="", key="blq_eq")
        btn_blq = st.form_submit_button("Aplicar bloqueo")
    if btn_blq:
        equipo = [x.strip() for x in blq_equipo.split(",") if x.strip()]
        destinos = [{"recurso": blq_recurso, "fecha": blq_fecha}]
        res = ejecutar(
            cliente.bloquear,
            usuario_seleccionado,
            motivo,
            blq_inicio,
            int(blq_dur),
            destinos,
            equipo,
            rol_seleccionado,
        )
        if res is not None:
            st.success("Bloqueo aplicado.")
            st.json(res)
