import streamlit as st
from streamlit_gsheets import GSheetsConnection
import holidays
import pandas as pd
from datetime import date, datetime, timedelta
from html import escape
import calendar
import hashlib
import uuid
import requests
from pathlib import Path

# --- 1. KONFIGURATION & STYLING ---
st.set_page_config(page_title="Team Kalender", layout="wide")

# Farben sind halbtransparent bzw. erben die Schriftfarbe, damit Hell- und Dunkelmodus funktionieren.
st.markdown("""
    <style>
    .block-container { padding-top: 1rem !important; }
    [data-testid="column"] { min-width: 150px; }
    .dot-container { display: flex; justify-content: center; gap: 1px; margin-top: 1px; flex-wrap: wrap; }
    .dot { height: 4px; width: 4px; border-radius: 50%; }
    .event-card { border-radius: 8px; margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; background: rgba(128,128,128,0.12); padding: 10px; }
    .event-card .sub { opacity: 0.65; }
    .sidebar-color-dot { height: 12px; width: 12px; border-radius: 50%; border: 1px solid rgba(128,128,128,0.6); display: inline-block; margin-top: 12px; }
    .cal-scroll { overflow-x: auto; }
    .cal-grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 6px; }
    .cal-grid-month { min-width: 700px; }
    .cal-grid-mini { gap: 2px; font-size: 13px; }
    .cal-head { font-weight: bold; padding: 2px 0; }
    .today-num { background: #ff4b4b; color: white; border-radius: 50%; min-width: 22px; height: 22px; display: inline-flex; align-items: center; justify-content: center; }
    .today-mini { border: 2px solid #ff4b4b; border-radius: 50%; padding: 0 3px; font-weight: bold; }
    .month-label { text-align: center; font-size: 1.4rem; font-weight: bold; }
    </style>
    """, unsafe_allow_html=True)

# --- 2. LOGO ---
# Verkleinertes Logo (ca. 90 KB statt 2,5 MB) direkt aus dem Repository
LOGO_PATH = Path(__file__).parent / "logo.webp"

col_l1, col_l2, col_l3 = st.columns([1, 1, 1])
with col_l2:
    try:
        st.image(str(LOGO_PATH), width="stretch")
    except Exception:
        # Falls das Bild nicht geladen werden kann, wird kein Fehler angezeigt
        st.write("🏗️ **Team Kalender**")

# --- 3. DATEN & VERBINDUNG ---
URL = "https://docs.google.com/spreadsheets/d/1pk6k10OKOEeR7JPfOm6AjRiccLTx6Fnh01MitDGEXsE/edit#gid=0"
conn = st.connection("gsheets", type=GSheetsConnection)
MONATS_NAMEN = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
LAND_CODE = "SH"
JAHR_MIN, JAHR_MAX = 2024, max(2030, date.today().year + 3)

# Wie lange (Sekunden) die Tabellen zwischengespeichert werden. Eigene Änderungen
# sind sofort sichtbar; Änderungen anderer spätestens nach dieser Zeit
# (oder sofort über "🔄 Neu laden").
SHEET_TTL = 60

# Ein Termin = eine Zeile: id | title | start | end | user
EVENT_COLS = ["id", "title", "start", "end", "user"]
BACKUP_SHEET = "events_alt_backup"

calendar.setfirstweekday(calendar.MONDAY)

# --- FARB-DEFINITIONEN (DEZENT) ---
COLOR_FERIEN_BG = "rgba(249, 231, 159, 0.22)" # Sanftes Gold, hell & dunkel lesbar
COLOR_FERIEN_BORDER = "#F9E79F"             # Milder Goldton
COLOR_FERIEN_TEXT = "#9A7D0A"               # Dunklerer Goldton für Text/Etikett
COLOR_BORDER = "rgba(128, 128, 128, 0.45)"
COLOR_TODAY = "#ff4b4b"


def _parse_dates(s):
    """Liest Datumswerte robust: zuerst ISO (2026-12-07), sonst deutsch (07.12.2026)."""
    s = s.astype("string").str.strip()
    d = pd.to_datetime(s, format="ISO8601", errors="coerce")
    rest = d.isna() & s.notna() & (s != "")
    if rest.any():
        d.loc[rest] = pd.to_datetime(s[rest], dayfirst=True, format="mixed", errors="coerce")
    return d.dt.date


def _text(s):
    return s.fillna("").astype(str).str.strip().replace({"nan": ""})


def _with_ids(df):
    """Fehlende IDs aus dem Inhalt ableiten – so bleiben sie bei jedem Lesen gleich."""
    ids, seen = [], {}
    for i, t, s, e, u in zip(df["id"], df["title"], df["start"], df["end"], df["user"]):
        if i: ids.append(i); continue
        key = f"{t}|{s}|{e}|{u}"
        seen[key] = seen.get(key, 0) + 1
        ids.append("e" + hashlib.sha1(f"{key}|{seen[key]}".encode()).hexdigest()[:10])
    df["id"] = ids
    return df


def _from_old_format(raw):
    """Altes Format (eine Zeile pro Tag) zu Terminen mit von/bis zusammenfassen."""
    df = pd.DataFrame({"title": _text(raw["title"]) if "title" in raw else "", "user": _text(raw["user"]) if "user" in raw else "",
                       "date": _parse_dates(raw["date"])}).dropna(subset=["date"])
    rows = []
    for (user, title), g in df.sort_values("date").groupby(["user", "title"], sort=False):
        dates = sorted(set(g["date"]))
        start = prev = dates[0]
        for d in dates[1:] + [None]:
            if d is None or (d - prev).days > 1:
                rows.append({"id": "", "title": title, "start": start, "end": prev, "user": user})
                start = d
            prev = d
    return pd.DataFrame(rows, columns=EVENT_COLS)


def events_from_sheet(raw):
    """Gibt (Termine, ist_altes_format) zurück."""
    raw = raw.copy()
    raw.columns = [str(c).strip() for c in raw.columns]
    raw = raw.dropna(how="all")
    if "start" not in raw.columns and "date" in raw.columns:
        df, old = _from_old_format(raw), True
    else:
        for c in EVENT_COLS:
            if c not in raw.columns: raw[c] = None
        df, old = raw[EVENT_COLS].copy(), False
        df["start"], df["end"] = _parse_dates(df["start"]), _parse_dates(df["end"])
        df["end"] = df["end"].where(df["end"].notna(), df["start"])
        df = df.dropna(subset=["start"])
        df["end"] = [max(s, e) for s, e in zip(df["start"], df["end"])]
        for c in ["id", "title", "user"]: df[c] = _text(df[c])
    df = _with_ids(df.reset_index(drop=True))
    return df.sort_values(["start", "user", "title"]).reset_index(drop=True), old


def events_to_sheet(df):
    out = df[EVENT_COLS].copy()
    out["start"] = [d.isoformat() for d in out["start"]]
    out["end"] = [d.isoformat() for d in out["end"]]
    return out


def _clean_users(u):
    u = u.copy()
    for c in ["name", "color"]:
        if c not in u.columns: u[c] = None
    u = u.dropna(subset=["name"])
    u["name"] = u["name"].astype(str).str.strip()
    return u[u["name"] != ""].reset_index(drop=True)


def read_users():
    return _clean_users(conn.read(spreadsheet=URL, worksheet="users", ttl=0))


def read_events():
    """Liest die Termine direkt (ohne Cache). Gibt (Termine, ist_altes_format) zurück."""
    return events_from_sheet(conn.read(spreadsheet=URL, worksheet="events", ttl=0))


@st.cache_data(ttl=SHEET_TTL, show_spinner="Lade Kalender …")
def load_data():
    # Fehler werden nicht gecacht -> beim nächsten Klick wird es erneut versucht
    return read_users(), read_events()[0]


def _events_ws():
    return conn.client._select_worksheet(spreadsheet=URL, worksheet="events")


def backup_old_events():
    """Vor der Umstellung aufs neue Format einmalig eine Kopie des alten Blatts anlegen."""
    try:
        ws = _events_ws()
        if BACKUP_SHEET not in [w.title for w in ws.spreadsheet.worksheets()]:
            ws.duplicate(new_sheet_name=BACKUP_SHEET)
    except Exception:
        pass  # Zur Not bleibt der Versionsverlauf von Google Sheets


def _done(msg):
    load_data.clear()
    st.session_state["flash"] = msg
    st.rerun()


def write_sheet(worksheet, df, msg):
    """Schreibt ein ganzes Tabellenblatt und lädt danach nur die Tabellen neu (Ferien-Cache bleibt)."""
    conn.update(spreadsheet=URL, worksheet=worksheet, data=df)
    _done(msg)


def save_events(df, was_old, msg):
    if was_old: backup_old_events()
    write_sheet("events", events_to_sheet(df), msg)


def append_event(title, start, end, user):
    """Neuen Termin nur unten anhängen statt das ganze Blatt neu zu schreiben."""
    new = {"id": "e" + uuid.uuid4().hex[:10], "title": title, "start": start.isoformat(), "end": end.isoformat(), "user": user}
    try:
        ws = _events_ws()
        header = [str(h).strip() for h in ws.row_values(1)]
    except Exception:
        header = []
    if all(c in header for c in EVENT_COLS):
        ws.append_rows([[new.get(h, "") for h in header]], value_input_option="RAW")
        _done("✅ Eintrag gespeichert")
    # Altes Format oder leeres Blatt: einmal komplett im neuen Format schreiben
    cur, old = read_events()
    new_row = dict(new, start=start, end=end)
    save_events(pd.concat([cur, pd.DataFrame([new_row])], ignore_index=True), old, "✅ Eintrag gespeichert")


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


def fmt_range(s, e, year=False):
    f = "%d.%m.%Y" if year else "%d.%m."
    return s.strftime(f) if s == e else f"{s.strftime('%d.%m.')}–{e.strftime(f)}"


if "flash" in st.session_state:
    st.toast(st.session_state.pop("flash"))

try:
    df_users, df_events = load_data()
except Exception as ex:
    st.error(f"Google Sheets konnte nicht gelesen werden: {ex}")
    df_users, df_events = pd.DataFrame(columns=["name", "color"]), pd.DataFrame(columns=EVENT_COLS)

USER_COLORS = dict(zip(df_users["name"], df_users["color"]))

# --- 4. SIDEBAR ---
st.session_state.setdefault("jahr", min(max(date.today().year, JAHR_MIN), JAHR_MAX))
st.session_state.setdefault("monat", date.today().month)

def shift_month(delta):
    m, y = st.session_state["monat"] + delta, st.session_state["jahr"]
    if m < 1: m, y = 12, y - 1
    if m > 12: m, y = 1, y + 1
    if JAHR_MIN <= y <= JAHR_MAX:
        st.session_state["monat"], st.session_state["jahr"] = m, y

def goto_today():
    st.session_state["monat"], st.session_state["jahr"] = date.today().month, date.today().year

st.sidebar.title("⚙️ Einstellungen")
if st.sidebar.button("🔄 Neu laden"):
    st.cache_data.clear()
    st.rerun()

view_mode = st.sidebar.radio("Ansicht:", ["Monat", "Jahr", "Liste"])
selected_year = st.sidebar.number_input("Jahr:", min_value=JAHR_MIN, max_value=JAHR_MAX, key="jahr")
selected_month = st.session_state["monat"]
if view_mode == "Monat":
    # Monatsauswahl wie beim Jahr (− / +), wechselt am Jahresende automatisch das Jahr
    # Monatsauswahl im Stil des Jahresfelds. Die Farben werden aus der Schriftfarbe
    # abgeleitet und passen so automatisch zum Hell- und Dunkelmodus.
    st.sidebar.markdown("""<style>
    .st-key-monat_box { background: rgba(128,128,128,0.08); background: color-mix(in srgb, currentColor 4.7%, transparent);
        border: 1px solid rgba(128,128,128,0.3); border-color: color-mix(in srgb, currentColor 19%, transparent);
        border-radius: 8px; height: 40px; overflow: hidden; padding: 0 0 0 12px; justify-content: center; }
    .st-key-monat_box [data-testid="stHorizontalBlock"] { gap: 0 !important; flex-wrap: nowrap !important; }
    .st-key-monat_box [data-testid="stColumn"] { min-width: 0 !important; }
    .st-key-monat_box [data-testid="stColumn"]:first-child { flex: 1 1 auto !important; width: auto !important; }
    .st-key-monat_box [data-testid="stColumn"]:not(:first-child) { flex: 0 0 32px !important; width: 32px !important; }
    .st-key-monat_box [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
    .st-key-monat_box p { font-size: 14px; margin: 0; }
    .st-key-monat_box button { width: 32px; height: 38px; min-height: 38px; padding: 0; border: none; border-radius: 0; background: transparent; box-shadow: none; color: inherit; }
    .st-key-monat_box button:hover { background: #ca404e; color: white; }
    .st-key-monat_box button:focus:not(:hover), .st-key-monat_box button:active:not(:hover) { background: transparent; color: inherit; box-shadow: none; }
    /* gleiche 8x8-Symbole wie beim Jahresfeld */
    .st-key-monat_box button { display: flex; align-items: center; justify-content: center; }
    .st-key-monat_box button > div { display: none !important; }
    .st-key-monat_box button::after { content: ""; width: 8px; height: 8px; background-color: currentColor; -webkit-mask: var(--ico) center / 8px 8px no-repeat; mask: var(--ico) center / 8px 8px no-repeat; }
    .st-key-s_prev button { --ico: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 8'%3E%3Cpath d='M0 3v2h8V3H0z'/%3E%3C/svg%3E"); }
    .st-key-s_next button { --ico: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 8'%3E%3Cpath d='M3 0v3H0v2h3v3h2V5h3V3H5V0H3z'/%3E%3C/svg%3E"); }
    </style><div style="font-size:14px; line-height:24px; height:24px; margin-bottom:4px;">Monat:</div>""", unsafe_allow_html=True)
    with st.sidebar.container(key="monat_box"):
        s1, s2, s3 = st.columns([4, 1, 1], vertical_alignment="center", gap="small")
        s1.markdown(MONATS_NAMEN[selected_month-1])
        s2.button(":material/remove:", on_click=shift_month, args=(-1,), key="s_prev")
        s3.button(":material/add:", on_click=shift_month, args=(1,), key="s_next")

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

# Termine des gewählten Jahres einmal auf Tage verteilen statt für jeden Tag zu filtern
EVENTS_BY_DAY = {}
_y0, _y1 = date(selected_year, 1, 1), date(selected_year, 12, 31)
for t_, s_, e_, u_ in zip(df_ev_filt["title"], df_ev_filt["start"], df_ev_filt["end"], df_ev_filt["user"]):
    d_, last_ = max(s_, _y0), min(e_, _y1)
    while d_ <= last_:
        EVENTS_BY_DAY.setdefault(d_, []).append((t_, u_))
        d_ += timedelta(days=1)

# --- 5. LOGIK ---
de_hols = holidays.Germany(subdiv=LAND_CODE, years=selected_year)

def get_ferien_info(d):
    for s, e, name in FERIEN:
        if s <= d <= e: return True, name
    return False, ""

def render_day(d_obj, compact=False):
    is_f, f_name = get_ferien_info(d_obj)
    h_name = de_hols.get(d_obj) if show_hols else None
    u_evs = EVENTS_BY_DAY.get(d_obj, [])

    is_today = d_obj == date.today()
    ferien_bg = COLOR_FERIEN_BG if is_f else "transparent"
    border_color = COLOR_FERIEN_BORDER if is_f else COLOR_BORDER

    if compact:
        f_style = f"background:{ferien_bg}; border-radius:2px;" if is_f else ""
        num = f"<span class='today-mini'>{d_obj.day}</span>" if is_today else str(d_obj.day)
        dots = ("<div class='dot' style='background:#e74c3c;'></div>" if h_name else "")
        dots += "".join(f"<div class='dot' style='background:{USER_COLORS.get(u, '#3498db')};'></div>" for u in dict.fromkeys(u for _, u in u_evs))
        return f"<div style='text-align:center; {f_style}'>{num}<div class='dot-container'>{dots}</div></div>"

    outline = f"outline:2px solid {COLOR_TODAY}; outline-offset:-1px;" if is_today else ""
    num = f"<span class='today-num'>{d_obj.day}</span>" if is_today else str(d_obj.day)
    html = f"<div style='border:1px solid {border_color}; border-top: 3px solid {border_color}; background:{ferien_bg}; {outline} padding:5px; min-height:85px; border-radius:5px;'>"
    html += f"<div style='display:flex; justify-content:space-between; align-items:center;'><b style='font-size:14px;'>{num}</b>"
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

EV_IDS = df_events["id"].tolist()
EV_LABEL = {r.id: f"{r.title} ({fmt_range(r.start, r.end, year=True)}) - {r.user}" for r in df_events.itertuples()}
EV_BY_ID = {r.id: r for r in df_events.itertuples()}
USER_NAMES = df_users["name"].tolist()

with c1.expander("➕ Neuer Eintrag"):
    with st.form("add"):
        t = st.text_input("Titel")
        ca, cb = st.columns(2)
        ds, de = ca.date_input("Von", date.today(), format="DD.MM.YYYY"), cb.date_input("Bis", date.today(), format="DD.MM.YYYY")
        u = st.selectbox("Wer?", USER_NAMES)
        if st.form_submit_button("Eintragen"):
            if t.strip() and u:
                append_event(t.strip(), ds, max(ds, de), u)

# Bearbeiten/Löschen lesen vorher frisch aus dem Sheet und arbeiten über die feste ID,
# damit gleichzeitige Änderungen anderer nicht überschrieben werden.
with c2.expander("✏️ Bearbeiten"):
    if EV_IDS:
        sel = st.selectbox("Eintrag wählen", EV_IDS, format_func=EV_LABEL.get, key="edit_ev")
        ref = EV_BY_ID[sel]
        with st.form("edit"):
            nt = st.text_input("Titel", ref.title)
            ca, cb = st.columns(2)
            ns = ca.date_input("Von", ref.start, format="DD.MM.YYYY")
            ne = cb.date_input("Bis", ref.end, format="DD.MM.YYYY")
            nu = st.selectbox("Nutzer", USER_NAMES, index=USER_NAMES.index(ref.user) if ref.user in USER_NAMES else 0)
            if st.form_submit_button("Speichern"):
                cur, old = read_events()
                mask = cur["id"] == sel
                if not mask.any():
                    st.error("Der Eintrag wurde inzwischen geändert oder gelöscht. Bitte neu laden.")
                else:
                    cur.loc[mask, ["title", "user"]] = [nt.strip() or ref.title, nu]
                    cur.loc[mask, "start"], cur.loc[mask, "end"] = ns, max(ns, ne)
                    save_events(cur, old, "✅ Änderung gespeichert")

with c3.expander("🗑️ Löschen"):
    if EV_IDS:
        idx_d = st.selectbox("Eintrag wählen", EV_IDS, format_func=EV_LABEL.get, key="del_ev")
        if st.button("Löschen", type="primary"):
            cur, old = read_events()
            save_events(cur[cur["id"] != idx_d], old, "🗑️ Eintrag gelöscht")

# --- 7. RENDERING ---
if view_mode == "Monat":
    n1, n2, n3, n4 = st.columns([1, 4, 1, 1], vertical_alignment="center")
    n1.button(":material/remove:", on_click=shift_month, args=(-1,), width="stretch", key="m_prev")
    n2.markdown(f"<div class='month-label'>{MONATS_NAMEN[selected_month-1]} {selected_year}</div>", unsafe_allow_html=True)
    n3.button(":material/add:", on_click=shift_month, args=(1,), width="stretch", key="m_next")
    n4.button("Heute", on_click=goto_today, width="stretch", key="m_today")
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
    for r in df_ev_filt.itertuples():
        l_items.append({"d": r.start, "t": r.title, "u": r.user, "type": "ev", "info": fmt_range(r.start, r.end)})
    if show_hols:
        for d, n in de_hols.items():
            if d.year == selected_year: l_items.append({"d": d, "t": n, "u": "Feiertag", "type": "hol", "info": ""})
    for s_f, e_f, n_f in FERIEN:
        l_items.append({"d": s_f, "t": n_f, "u": "Ferien", "type": "fer", "info": fmt_range(s_f, e_f)})
    cards = []
    for item in sorted(l_items, key=lambda x: x["d"]):
        if item["type"] == "ev": c = USER_COLORS.get(item["u"], "#3498db")
        elif item["type"] == "hol": c = "#e74c3c"
        else: c = COLOR_FERIEN_BORDER
        cards.append(f'<div class="event-card" style="border-left:5px solid {c};"><div><small>{item["d"].strftime("%d.%m.%Y")}</small><br><b>{escape(str(item["t"]))}</b><br><small class="sub">{item["info"]}</small></div><div style="background:{c}; color:{COLOR_FERIEN_TEXT if item["type"]=="fer" else "white"}; padding:3px 10px; border-radius:12px; font-size:10px; font-weight:bold;">{escape(str(item["u"]))}</div></div>')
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
                cur = read_users()
                if nu.lower() in [n.lower() for n in cur["name"].tolist()]: st.error("Existiert bereits!")
                else:
                    write_sheet("users", pd.concat([cur, pd.DataFrame([{"name": nu, "color": nc}])], ignore_index=True), "✅ Nutzer hinzugefügt")
    with t2:
        if not df_users.empty:
            u_e = st.selectbox("Nutzer", USER_NAMES, key="u_edit")
            idx = df_users[df_users["name"] == u_e].index[0]
            new_c = st.color_picker("Farbe", df_users.at[idx, "color"], key="c_edit")
            if st.button("Aktualisieren"):
                cur = read_users()
                cur.loc[cur["name"] == u_e, "color"] = new_c
                write_sheet("users", cur, "✅ Farbe gespeichert")
    with t3:
        if not df_users.empty:
            u_d = st.selectbox("Löschen", USER_NAMES, key="u_del")
            if st.button("Unwiderruflich Löschen", type="primary"):
                cur = read_users()
                write_sheet("users", cur[cur["name"] != u_d], "🗑️ Nutzer gelöscht")

# --- 9. DATEN-VERWALTUNG & ROLLIERENDES ARCHIV ---
st.sidebar.markdown("---")
with st.sidebar.expander("📦 Daten-Verwaltung"):
    if st.button("🔄 Cache leeren"):
        st.cache_data.clear()
        st.rerun()

    st.markdown("**Rollierendes Archiv**")

    # Heute minus 365 Tage = Unsere Grenze (maßgeblich ist das Ende eines Termins)
    cutoff_date = date.today() - timedelta(days=365)

    if not df_events.empty:
        n_old = sum(e < cutoff_date for e in df_events["end"])

        if n_old > 0:
            st.warning(f"{n_old} Termine sind älter als 1 Jahr (vor dem {cutoff_date.strftime('%d.%m.%Y')}).")

            if st.button("Alte Termine jetzt archivieren"):
                try:
                    cur, old = read_events()
                    is_old = cur["end"] < cutoff_date
                    arch_raw = conn.read(spreadsheet=URL, worksheet="archiv", ttl=0)
                    arch = events_from_sheet(arch_raw)[0] if not arch_raw.dropna(how="all").empty else pd.DataFrame(columns=EVENT_COLS)
                    conn.update(spreadsheet=URL, worksheet="archiv", data=events_to_sheet(pd.concat([arch, cur[is_old]], ignore_index=True)))
                    save_events(cur[~is_old], old, "📦 Alte Termine archiviert")
                except Exception as e:
                    st.error(f"Fehler beim Archivieren: {e}")
        else:
            st.info(f"Alles aktuell. Nächste Archivierung nötig für Termine vor dem {cutoff_date.strftime('%d.%m.%Y')}.")
