import streamlit as st
from streamlit_gsheets import GSheetsConnection
import holidays
import pandas as pd
from datetime import date, datetime, timedelta
from html import escape
import calendar
import requests

# --- 1. KONFIGURATION & STYLING ---
st.set_page_config(page_title="Team Kalender", layout="wide")

st.markdown("""
    <style>
    .block-container { padding-top: 1rem !important; }
    [data-testid="column"] { min-width: 150px; }
    .dot-container { display: flex; justify-content: center; gap: 1px; margin-top: 1px; flex-wrap: wrap; }
    .dot { height: 4px; width: 4px; border-radius: 50%; }
    .event-card { border-radius: 8px; margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; box-shadow: 2px 2px 5px rgba(0,0,0,0.1); }
    .sidebar-color-dot { height: 12px; width: 12px; border-radius: 50%; border: 1px solid #555; display: inline-block; margin-top: 12px; }
    .cal-scroll { overflow-x: auto; }
    .cal-grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 6px; }
    .cal-grid-month { min-width: 700px; }
    .cal-grid-mini { gap: 2px; font-size: 13px; }
    .cal-head { font-weight: bold; padding: 2px 0; }
    </style>
    """, unsafe_allow_html=True)

# --- 2. LOGO ---
# Direkter Raw-Link ist stabiler als der Umweg über github.com/blob/...
LOGO_URL = "https://raw.githubusercontent.com/Schaui/Kalender/main/Gemini_Generated_Image_cn6fltcn6fltcn6f.png"

col_l1, col_l2, col_l3 = st.columns([1, 1, 1])
with col_l2:
    try:
        st.image(LOGO_URL, width="stretch")
    except Exception:
        # Falls das Bild nicht geladen werden kann, wird kein Fehler angezeigt
        st.write("🏗️ **Team Kalender**")

# --- 3. DATEN & VERBINDUNG ---
URL = "https://docs.google.com/spreadsheets/d/1pk6k10OKOEeR7JPfOm6AjRiccLTx6Fnh01MitDGEXsE/edit#gid=0"
conn = st.connection("gsheets", type=GSheetsConnection)
MONATS_NAMEN = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
LAND_CODE = "SH"

# Wie lange (Sekunden) die Tabellen zwischengespeichert werden. Eigene Änderungen
# sind sofort sichtbar; Änderungen anderer spätestens nach dieser Zeit
# (oder sofort über "🔄 Neu laden").
SHEET_TTL = 300

calendar.setfirstweekday(calendar.MONDAY)

# --- FARB-DEFINITIONEN (DEZENT) ---
COLOR_FERIEN_BG = "rgba(254, 249, 231, 0.4)" # Sehr sanftes Creme
COLOR_FERIEN_BORDER = "#F9E79F"             # Milder Goldton
COLOR_FERIEN_TEXT = "#9A7D0A"               # Dunklerer Goldton für Text/Etikett


def _clean_users(u):
    u = u.copy()
    for c in ["name", "color"]:
        if c not in u.columns: u[c] = None
    u = u.dropna(subset=["name"])
    u["name"] = u["name"].astype(str).str.strip()
    return u[u["name"] != ""].reset_index(drop=True)


def _clean_events(e):
    e = e.copy()
    for c in ["title", "date", "user"]:
        if c not in e.columns: e[c] = None
    # Datum einheitlich als Text "JJJJ-MM-TT" (so wird es auch gespeichert)
    e["date"] = pd.to_datetime(e["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    return e.dropna(subset=["date"]).reset_index(drop=True)


def read_sheet(worksheet):
    """Liest ein Tabellenblatt direkt (ohne Cache) aus Google Sheets."""
    df = conn.read(spreadsheet=URL, worksheet=worksheet, ttl=0)
    return _clean_users(df) if worksheet == "users" else _clean_events(df)


@st.cache_data(ttl=SHEET_TTL, show_spinner="Lade Kalender …")
def load_data():
    # Fehler werden nicht gecacht -> beim nächsten Klick wird es erneut versucht
    return read_sheet("users"), read_sheet("events")


def write_sheet(worksheet, df):
    """Schreibt ein Tabellenblatt und lädt danach nur die Tabellen neu (Ferien-Cache bleibt)."""
    conn.update(spreadsheet=URL, worksheet=worksheet, data=df)
    load_data.clear()
    st.rerun()


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def get_ferien(land_code, jahr):
    try:
        url = f"https://openholidaysapi.org/SchoolHolidays?countryIsoCode=DE&subdivisionCode=DE-{land_code}&validFrom={jahr}-01-01&validTo={jahr}-12-31"
        r = requests.get(url, timeout=5)
        if r.status_code == 200:
            return r.json()
    except Exception: pass
    return []


def ferien_perioden(ferien_daten):
    """Liste von (start, ende, kurzname) – einmal geparst statt für jeden Tag."""
    out = []
    for f in ferien_daten:
        try:
            s = datetime.strptime(f["startDate"], "%Y-%m-%d").date()
            e = datetime.strptime(f["endDate"], "%Y-%m-%d").date()
            name = f.get("name", [{"text": "Ferien"}])[0]["text"]
            out.append((s, e, name.split(" ")[0].capitalize()))
        except Exception: continue
    return out


try:
    df_users, df_events = load_data()
except Exception as ex:
    st.error(f"Google Sheets konnte nicht gelesen werden: {ex}")
    df_users, df_events = pd.DataFrame(columns=["name", "color"]), pd.DataFrame(columns=["title", "date", "user"])

USER_COLORS = dict(zip(df_users["name"], df_users["color"]))

# --- 4. SIDEBAR ---
st.sidebar.title("⚙️ Einstellungen")
if st.sidebar.button("🔄 Neu laden"):
    st.cache_data.clear()
    st.rerun()

view_mode = st.sidebar.radio("Ansicht:", ["Monat", "Jahr", "Liste"])
selected_year = st.sidebar.number_input("Jahr:", min_value=2024, max_value=2030, value=date.today().year)
selected_month = (MONATS_NAMEN.index(st.sidebar.select_slider("Monat:", options=MONATS_NAMEN, value=MONATS_NAMEN[date.today().month-1])) + 1) if view_mode == "Monat" else date.today().month

st.sidebar.subheader("Anzeige")
show_hols = st.sidebar.checkbox("Feiertage 🔴", value=True)
show_ferien = st.sidebar.checkbox("Ferien 🟡", value=True)

ferien_daten = get_ferien(LAND_CODE, selected_year)
FERIEN = ferien_perioden(ferien_daten) if show_ferien else []

st.sidebar.markdown("---")
visible_users = []
if not df_users.empty:
    for _, row in df_users.iterrows():
        c_left, c_right = st.sidebar.columns([0.85, 0.15])
        if c_left.checkbox(row['name'], value=True, key=f"f_{row['name']}"):
            visible_users.append(row['name'])
        c_right.markdown(f'<div class="sidebar-color-dot" style="background-color:{row["color"]};"></div>', unsafe_allow_html=True)

df_ev_filt = df_events[df_events["user"].isin(visible_users)] if not df_events.empty else df_events

# Termine einmal nach Datum gruppieren statt für jeden Tag zu filtern
EVENTS_BY_DAY = {}
for t_, d_, u_ in zip(df_ev_filt["title"], df_ev_filt["date"], df_ev_filt["user"]):
    EVENTS_BY_DAY.setdefault(d_, []).append((t_, u_))

# --- 5. LOGIK ---
de_hols = holidays.Germany(subdiv=LAND_CODE, years=selected_year)

def get_ferien_info(d):
    for s, e, name in FERIEN:
        if s <= d <= e: return True, name
    return False, ""

def render_day(d_obj, compact=False):
    is_f, f_name = get_ferien_info(d_obj)
    h_name = de_hols.get(d_obj) if show_hols else None
    u_evs = EVENTS_BY_DAY.get(str(d_obj), [])

    is_today = d_obj == date.today()
    bg = "rgba(255, 255, 255, 0.08)" if is_today else "transparent"
    ferien_bg = COLOR_FERIEN_BG if is_f else "transparent"
    border_color = COLOR_FERIEN_BORDER if is_f else "#444"

    if compact:
        f_style = f"background:{ferien_bg}; border-radius:2px;" if is_f else ""
        dots = ("<div class='dot' style='background:#e74c3c;'></div>" if h_name else "")
        dots += "".join(f"<div class='dot' style='background:{USER_COLORS.get(u, '#3498db')};'></div>" for u in dict.fromkeys(u for _, u in u_evs))
        return f"<div style='text-align:center; {f_style}'>{d_obj.day}<div class='dot-container'>{dots}</div></div>"

    html = f"<div style='border:1px solid {border_color}; border-top: 3px solid {border_color}; background-color:{bg}; background-image: linear-gradient({ferien_bg}, {ferien_bg}); padding:5px; min-height:85px; border-radius:5px;'>"
    html += f"<div style='display:flex; justify-content:space-between; align-items:center;'><b style='font-size:14px;'>{d_obj.day}</b>"
    if is_f: html += f"<span style='background:{COLOR_FERIEN_BORDER}; color:{COLOR_FERIEN_TEXT}; font-size:9px; font-weight:bold; padding:1px 4px; border-radius:3px;'>{escape(f_name)}</span>"
    html += "</div>"

    if h_name: html += f"<div style='background:#e74c3c; color:white; padding:2px; font-size:10px; border-radius:3px; margin-top:2px;'>{escape(h_name)}</div>"
    for title, user in u_evs:
        c = USER_COLORS.get(user, "#555")
        html += f"<div style='background:{c}; color:white; padding:2px; margin-top:3px; font-size:11px; font-weight:bold; border-radius:3px; text-align:center;'>{escape(str(title))}</div>"
    return html + "</div>"

def render_month_grid(year, month, compact=False):
    """Ein ganzer Monat als ein einziges HTML-Element (statt ~40 Streamlit-Spalten)."""
    cells = [] if compact else [f"<div class='cal-head'>{d}</div>" for d in WOCHENTAGE]
    for week in calendar.monthcalendar(year, month):
        for day in week:
            cells.append(render_day(date(year, month, day), compact) if day else "<div></div>")
    cls = "cal-grid cal-grid-mini" if compact else "cal-grid cal-grid-month"
    return f"<div class='cal-scroll'><div class='{cls}'>{''.join(cells)}</div></div>"

# --- 6. NAVIGATION & CRUD ---
st.title(f"📅 Team-Kalender {selected_year}")
c1, c2, c3 = st.columns(3)

def get_grouped_event_list(df):
    if df.empty: return [], []
    df_g = df.copy()
    df_g["date"] = pd.to_datetime(df_g["date"]).dt.date
    df_g = df_g.sort_values(["user", "title", "date"])
    display_list, data_refs = [], []
    for (user, title), group in df_g.groupby(["user", "title"]):
        dates = sorted(group["date"].tolist())
        start = dates[0]
        for i in range(1, len(dates) + 1):
            if i == len(dates) or (dates[i] - dates[i-1]).days > 1:
                end = dates[i-1]
                period = f"{start.strftime('%d.%m.')}-{end.strftime('%d.%m.')}" if start != end else f"{start.strftime('%d.%m.')}"
                display_list.append(f"{title} ({period}) - {user}")
                data_refs.append({"start": start, "end": end, "title": title, "user": user})
                if i < len(dates): start = dates[i]
    return display_list, data_refs

def block_mask(df, ref):
    d = pd.to_datetime(df["date"]).dt.date
    return (df["title"] == ref["title"]) & (df["user"] == ref["user"]) & (d >= ref["start"]) & (d <= ref["end"])

display_options, ref_data = get_grouped_event_list(df_events)

# Beim Speichern wird immer der aktuelle Stand frisch aus dem Sheet gelesen,
# damit gleichzeitige Änderungen anderer nicht überschrieben werden.
with c1.expander("➕ Neuer Eintrag"):
    with st.form("add"):
        t = st.text_input("Titel")
        ca, cb = st.columns(2)
        ds, de = ca.date_input("Von", date.today()), cb.date_input("Bis", date.today())
        u = st.selectbox("Wer?", df_users["name"].tolist() if not df_users.empty else [])
        if st.form_submit_button("Eintragen"):
            if t and u:
                f_e = de if de >= ds else ds
                new = [{"title": t, "date": str(ds + timedelta(days=i)), "user": u} for i in range((f_e - ds).days + 1)]
                cur = read_sheet("events")
                write_sheet("events", pd.concat([cur, pd.DataFrame(new)], ignore_index=True))

with c2.expander("✏️ Bearbeiten"):
    if display_options:
        sel = st.selectbox("Block wählen", range(len(display_options)), format_func=lambda x: display_options[x])
        ref = ref_data[sel]
        with st.form("edit"):
            nt = st.text_input("Titel", ref["title"])
            nu = st.selectbox("Nutzer", df_users["name"].tolist(), index=df_users["name"].tolist().index(ref["user"]) if ref["user"] in df_users["name"].values else 0)
            if st.form_submit_button("Speichern"):
                cur = read_sheet("events")
                mask = block_mask(cur, ref)
                cur.loc[mask, "title"], cur.loc[mask, "user"] = nt, nu
                write_sheet("events", cur)

with c3.expander("🗑️ Löschen"):
    if display_options:
        idx_d = st.selectbox("Block wählen", range(len(display_options)), format_func=lambda x: display_options[x], key="del_ev")
        if st.button("Löschen", type="primary"):
            cur = read_sheet("events")
            write_sheet("events", cur[~block_mask(cur, ref_data[idx_d])])

# --- 7. RENDERING ---
if view_mode == "Monat":
    st.markdown(render_month_grid(selected_year, selected_month), unsafe_allow_html=True)

elif view_mode == "Jahr":
    for r in range(4):
        cols = st.columns(3)
        for c in range(3):
            m = r * 3 + c + 1
            with cols[c]:
                st.write(f"**{MONATS_NAMEN[m-1]}**")
                st.markdown(render_month_grid(selected_year, m, compact=True), unsafe_allow_html=True)

else: # LISTE
    st.subheader("📋 Übersicht")
    l_items = []
    _, refs = get_grouped_event_list(df_ev_filt)
    for r in refs: l_items.append({"d": r["start"], "t": r["title"], "u": r["user"], "type": "ev", "info": f"{r['start'].strftime('%d.%m.')}-{r['end'].strftime('%d.%m.')}"})
    if show_hols:
        for d, n in de_hols.items():
            if d.year == selected_year: l_items.append({"d": d, "t": n, "u": "Feiertag", "type": "hol", "info": ""})
    for s_f, e_f, n_f in FERIEN:
        l_items.append({"d": s_f, "t": n_f, "u": "Ferien", "type": "fer", "info": f"{s_f.strftime('%d.%m.')}-{e_f.strftime('%d.%m.')}"})
    cards = []
    for item in sorted(l_items, key=lambda x: x["d"]):
        if item["type"] == "ev": c = USER_COLORS.get(item["u"], "#3498db")
        elif item["type"] == "hol": c = "#e74c3c"
        else: c = COLOR_FERIEN_BORDER
        cards.append(f'<div class="event-card" style="border-left:5px solid {c}; background:#262730; padding:10px;"><div><small>{item["d"].strftime("%d.%m.%Y")}</small><br><b>{escape(str(item["t"]))}</b><br><small style="color:#aaa">{item["info"]}</small></div><div style="background:{c}; color:{COLOR_FERIEN_TEXT if item["type"]=="fer" else "white"}; padding:3px 10px; border-radius:12px; font-size:10px; font-weight:bold;">{escape(str(item["u"]))}</div></div>')
    # Alle Karten in einem Element statt eines pro Eintrag
    st.markdown("".join(cards), unsafe_allow_html=True)

# --- 8. NUTZER VERWALTUNG ---
st.sidebar.markdown("---")
with st.sidebar.expander("👤 Nutzer verwalten"):
    t1, t2, t3 = st.tabs(["Neu", "Bearbeiten", "Löschen"])
    with t1:
        nu = st.text_input("Name", key="nu_new").strip()
        nc = st.color_picker("Farbe", "#3498db", key="nc_new")
        if st.button("Hinzufügen"):
            if nu:
                cur = read_sheet("users")
                if nu.lower() in [n.lower() for n in cur["name"].tolist()]: st.error("Existiert bereits!")
                else:
                    write_sheet("users", pd.concat([cur, pd.DataFrame([{"name": nu, "color": nc}])], ignore_index=True))
    with t2:
        if not df_users.empty:
            u_e = st.selectbox("Nutzer", df_users["name"].tolist(), key="u_edit")
            idx = df_users[df_users["name"] == u_e].index[0]
            new_c = st.color_picker("Farbe", df_users.at[idx, "color"], key="c_edit")
            if st.button("Aktualisieren"):
                cur = read_sheet("users")
                cur.loc[cur["name"] == u_e, "color"] = new_c
                write_sheet("users", cur)
    with t3:
        if not df_users.empty:
            u_d = st.selectbox("Löschen", df_users["name"].tolist(), key="u_del")
            if st.button("Unwiderruflich Löschen", type="primary"):
                cur = read_sheet("users")
                write_sheet("users", cur[cur["name"] != u_d])

# --- 9. DATEN-VERWALTUNG & ROLLIERENDES ARCHIV ---
st.sidebar.markdown("---")
with st.sidebar.expander("📦 Daten-Verwaltung"):
    if st.button("🔄 Cache leeren"):
        st.cache_data.clear()
        st.rerun()

    st.markdown("**Rollierendes Archiv**")

    # Heute minus 365 Tage = Unsere Grenze
    cutoff_str = str(date.today() - timedelta(days=365))
    cutoff_date = date.today() - timedelta(days=365)

    if not df_events.empty:
        # Datum liegt einheitlich als "JJJJ-MM-TT" vor -> Textvergleich genügt
        n_old = int((df_events["date"] < cutoff_str).sum())

        if n_old > 0:
            st.warning(f"{n_old} Termine sind älter als 1 Jahr (vor dem {cutoff_date.strftime('%d.%m.%Y')}).")

            if st.button("Alte Termine jetzt archivieren"):
                try:
                    cur = read_sheet("events")
                    old = cur["date"] < cutoff_str
                    df_archiv = conn.read(spreadsheet=URL, worksheet="archiv", ttl=0)
                    df_archiv_new = pd.concat([df_archiv, cur[old]], ignore_index=True) if not df_archiv.empty else cur[old]
                    conn.update(spreadsheet=URL, worksheet="archiv", data=df_archiv_new)
                    write_sheet("events", cur[~old])
                except Exception as e:
                    st.error(f"Fehler beim Archivieren: {e}")
        else:
            st.info(f"Alles aktuell. Nächste Archivierung nötig für Termine vor dem {cutoff_date.strftime('%d.%m.%Y')}.")
