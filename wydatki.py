import streamlit as st
import pandas as pd
import altair as alt
import numpy as np
from datetime import datetime
from zoneinfo import ZoneInfo
import gspread
from google.oauth2.service_account import Credentials
import re

st.set_page_config(page_title="Finanse", layout="centered")

# --- WSTRZYKNIĘCIE CUSTOM CSS ---
st.markdown("""
<style>
    div[data-testid="metric-container"] {
        background-color: #1a1c23;
        border: 1px solid #2d303e;
        padding: 5% 5% 5% 10%;
        border-radius: 8px;
        box-shadow: 0 4px 6px rgba(0,0,0,0.3);
    }
</style>
""", unsafe_allow_html=True)

st.title("Wydatki")

# --- OPTYMALIZACJA: POŁĄCZENIE I CACHOWANIE + OBRÓBKA DANYCH ---
@st.cache_resource
def get_google_sheet():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]
    skey = st.secrets["gcp_service_account"]
    credentials = Credentials.from_service_account_info(skey, scopes=scopes)
    client = gspread.authorize(credentials)
    
    sheet = client.open("PIWO") 
    return sheet.worksheet("WYDATKI")

@st.cache_data(ttl=600)
def fetch_data():
    try:
        worksheet = get_google_sheet()
        dane_surowe = worksheet.get_all_values()
        if len(dane_surowe) <= 1:
            return pd.DataFrame()
            
        df = pd.DataFrame(dane_surowe[1:], columns=dane_surowe[0])
        
        if 'Kwota' in df.columns:
            df['Kwota'] = df['Kwota'].astype(str).str.replace(',', '.').str.replace(' ', '').replace('', '0').astype(float)
            df['Data_Full'] = pd.to_datetime(df['Data'], errors='coerce')
            df['Data_Tylko'] = df['Data_Full'].dt.normalize()
            df = df.dropna(subset=['Data_Full']).copy()

            if 'Kategoria' in df.columns:
                df['Kategoria'] = df['Kategoria'].fillna('').astype(str).str.strip()
            
            if 'Typ' not in df.columns:
                df['Typ'] = 'Wydatek'
            else:
                df['Typ'] = df['Typ'].fillna('Wydatek').astype(str).str.strip().replace('', 'Wydatek')
            return df
        return pd.DataFrame()
    except Exception as e:
        st.error(f"Błąd pobierania danych: {e}")
        return pd.DataFrame()

def parsowanie_kwoty(wyrazenie):
    if not wyrazenie:
        return 0.0
    czyste = str(wyrazenie).replace(',', '.').replace(' ', '').lstrip('=')
    if not re.match(r'^[\d\+\-\*\/\.\(\)]+$', czyste):
        return -1.0
    try:
        wynik = float(eval(czyste))
        return round(wynik, 2)
    except Exception:
        return -1.0

# --- MAPOWANIE KOLORÓW KATEGORII ---
PALETA_KATEGORII = alt.Scale(
    domain=["JEDZENIE", "NAPOJE", "ALKOHOL", "SNUSY", "ROZRYWKA", "KOMUNIKACJA", "KOSZTY STAŁE", "XTB", "CHEMIA", "ZNAJOMI", "KAUCJA", "INNE"],
    range=["#e67e22", "#f1c40f", "#3498db", "#9b59b6", "#2ecc71", "#8B4513", "#7f8c8d", "#e74c3c", "#00cec9", "#e84393", "#badc58", "#95a5a6"]
)

dzisiaj = pd.Timestamp.now(tz=ZoneInfo('Europe/Warsaw')).normalize().tz_localize(None)
KAUCJA_START = pd.Timestamp("2027-01-01")

# ==========================================
# NAWIGACJA (LAZY LOADING ZAMIAST TABS)
# ==========================================
widok = st.segmented_control(
    "Nawigacja",
    ["📝 Wpis", "📅 Ten miesiąc", "📊 Wszystkie"],
    default="📝 Wpis",
    label_visibility="collapsed"
)
if widok is None:
    widok = "📝 Wpis"

# ------------------------------------------
# WIDOK 1: WPIS I HISTORIA (ZERO API NA STARCIE)
# ------------------------------------------
if widok == "📝 Wpis":
    typ_transakcji = st.radio("Rodzaj operacji:", ["Wydatek", "Wpływ"], horizontal=True)

    with st.form("expense_form", clear_on_submit=True):
        nowa_data = st.date_input("Data transakcji", value=datetime.today())
        
        col1, col2 = st.columns(2)
        with col1:
            kwota_input = st.text_input("Kwota (PLN)", placeholder="np. 9,99+2,30")
        with col2:
            if typ_transakcji == "Wydatek":
                lista_kategorii = [
                    "JEDZENIE", "NAPOJE", "ALKOHOL", "SNUSY", 
                    "KOMUNIKACJA", "ROZRYWKA", "KOSZTY STAŁE", 
                    "XTB", "CHEMIA", "ZNAJOMI", "KAUCJA", "INNE"
                ]
            else:
                lista_kategorii = [
                    "WYPŁATA", "VINTED / OLX", "ZAROBKI INNE", "ZWROT KAUCJI", "INNE"
                ]
            kategoria = st.selectbox("Kategoria", lista_kategorii, index=None, placeholder="Wybierz...")
        
        notatka = st.text_input("Notatka (opcjonalnie)")
        submitted = st.form_submit_button("Zapisz w bazie", use_container_width=True)
        
        if submitted:
            kwota = parsowanie_kwoty(kwota_input)
            if kwota > 0 and kategoria is not None:
                try:
                    worksheet = get_google_sheet()
                    obecny_czas = datetime.now(ZoneInfo("Europe/Warsaw")).time()
                    timestamp = datetime.combine(nowa_data, obecny_czas).strftime("%Y-%m-%d %H:%M:%S")
                    worksheet.append_row([timestamp, kwota, kategoria, notatka, typ_transakcji])
                    st.success(f"Dodano {typ_transakcji.lower()}: {kwota} PLN -> {kategoria}")
                    fetch_data.clear()
                except Exception as e:
                    st.error(f"Coś gruchnęło: {e}")
            elif kategoria is None:
                st.error("Błąd. Zanim zapiszesz, wybierz kategorię z listy.")
            else:
                st.error("Błąd. Wpisz poprawną kwotę lub równanie (np. 15.50 + 4,20).")

    st.write("")
    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("Cofnij (usuń ostatni wpis)", use_container_width=True):
            try:
                worksheet = get_google_sheet()
                wszystkie_dane = worksheet.get_all_values()
                if len(wszystkie_dane) > 1:
                    worksheet.delete_rows(len(wszystkie_dane))
                    st.success("Ostatni wpis wyparował z bazy.")
                    fetch_data.clear()
                else:
                    st.warning("Baza jest pusta (zostały same nagłówki).")
            except Exception as e:
                st.error(f"Błąd przy usuwaniu: {e}")
    with col_btn2:
        if st.button("Odśwież cache", use_container_width=True):
            fetch_data.clear()
            st.toast("Cache wyczyszczony!")

    st.divider()
    if st.toggle("Pokaż historię operacji", value=False):
        df = fetch_data()
        if not df.empty:
            dostepne_kolumny = [col for col in ['Data', 'Typ', 'Kategoria', 'Kwota', 'Notatka'] if col in df.columns]
            df_disp = df[dostepne_kolumny].iloc[::-1].copy()
            st.dataframe(df_disp.style.format({'Kwota': '{:.2f}'}), hide_index=True, use_container_width=True, height=450)
        else:
            st.info("Brak wpisów w bazie.")


# ------------------------------------------
# WIDOK 2: AKTUALNY MIESIĄC (FRAGMENT)
# ------------------------------------------
elif widok == "📅 Ten miesiąc":
    @st.fragment
    def render_miesiac():
        df = fetch_data()
        if df.empty:
            st.info("Dodaj pierwszą transakcję, żeby zobaczyć statystyki miesięczne.")
            return

        if 'miesiac_offset' not in st.session_state: 
            st.session_state.miesiac_offset = 0

        c1, c2, c3 = st.columns([1, 2, 1])
        with c1: 
            if st.button("Poprzedni", use_container_width=True): 
                st.session_state.miesiac_offset -= 1
                st.rerun(scope="fragment")
        with c3:
            if st.button("Następny", use_container_width=True): 
                st.session_state.miesiac_offset += 1
                st.rerun(scope="fragment")

        pierwszy_dzien_obecnego = dzisiaj.replace(day=1)
        aktywny_miesiac_start = pierwszy_dzien_obecnego + pd.DateOffset(months=st.session_state.miesiac_offset)
        aktywny_miesiac_koniec = aktywny_miesiac_start + pd.DateOffset(months=1) - pd.Timedelta(days=1)
        poprzedni_miesiac_start = aktywny_miesiac_start - pd.DateOffset(months=1)

        miesiace_pl = ['Styczeń', 'Luty', 'Marzec', 'Kwiecień', 'Maj', 'Czerwiec', 'Lipiec', 'Sierpień', 'Wrzesień', 'Październik', 'Listopad', 'Grudzień']
        nazwa_miesiaca = f"{miesiace_pl[aktywny_miesiac_start.month - 1]} {aktywny_miesiac_start.year}"
        nazwa_poprzedniego = f"{miesiace_pl[poprzedni_miesiac_start.month - 1]} {poprzedni_miesiac_start.year}"
        
        with c2: 
            st.markdown(f"<h4 style='text-align: center; margin-top: 0;'>{nazwa_miesiaca}</h4>", unsafe_allow_html=True)
        
        df_wybrany = df[(df['Data_Tylko'] >= aktywny_miesiac_start) & (df['Data_Tylko'] <= aktywny_miesiac_koniec)].copy()
        df_poprzedni = df[(df['Data_Tylko'] >= poprzedni_miesiac_start) & (df['Data_Tylko'] < aktywny_miesiac_start)].copy()
        
        df_wybrany_wydatki = df_wybrany[df_wybrany['Typ'] == 'Wydatek']
        df_wybrany_wplywy = df_wybrany[df_wybrany['Typ'] == 'Wpływ']
        
        suma_wydatkow = df_wybrany_wydatki['Kwota'].sum()
        suma_wplywow = df_wybrany_wplywy['Kwota'].sum()
        bilans = suma_wplywow - suma_wydatkow
        
        suma_wydatkow_poprz = df_poprzedni[df_poprzedni['Typ'] == 'Wydatek']['Kwota'].sum()
        suma_wplywow_poprz = df_poprzedni[df_poprzedni['Typ'] == 'Wpływ']['Kwota'].sum()
        bilans_poprz = suma_wplywow_poprz - suma_wydatkow_poprz
        
        delta_bilans = bilans - bilans_poprz
        delta_wplywy = suma_wplywow - suma_wplywow_poprz
        delta_wydatki = suma_wydatkow - suma_wydatkow_poprz
        
        m1, m2, m3 = st.columns(3)
        m1.metric("Bilans Netto", f"{bilans:.2f} PLN", f"{delta_bilans:.2f} PLN m/m")
        m2.metric("Wpływy", f"{suma_wplywow:.2f} PLN", f"{delta_wplywy:.2f} PLN m/m")
        m3.metric("Wydatki", f"{suma_wydatkow:.2f} PLN", f"{delta_wydatki:.2f} PLN m/m", delta_color="inverse")
        
        st.write("")
        st.markdown("**Struktura wydatków (wybrany miesiąc)**")
        if not df_wybrany_wydatki.empty:
            donut = alt.Chart(df_wybrany_wydatki.groupby('Kategoria')['Kwota'].sum().reset_index()).mark_arc(innerRadius=45).encode(
                theta='Kwota:Q', 
                color=alt.Color('Kategoria:N', scale=PALETA_KATEGORII, legend=alt.Legend(orient="bottom", title=None, columns=2)), 
                tooltip=['Kategoria', alt.Tooltip('Kwota:Q', format='.2f', title='PLN')]
            ).properties(height=380)
            st.altair_chart(donut, use_container_width=True)
        else:
            st.info("Brak wydatków w wybranym miesiącu.")

        st.divider()
        st.markdown(f"**Porównanie wydatków: {nazwa_miesiaca} vs {nazwa_poprzedniego} vs Średnia**")

        ukryj_stale = st.toggle("Ukryj KOSZTY STAŁE (lepsza skala dla reszty)", value=False)
        
        df_wybrany_wyd_copy = df_wybrany_wydatki.copy()
        df_wybrany_wyd_copy['Okres'] = nazwa_miesiaca
        
        df_poprzedni_wyd_copy = df_poprzedni[df_poprzedni['Typ'] == 'Wydatek'].copy()
        df_poprzedni_wyd_copy['Okres'] = nazwa_poprzedniego
        
        df_wydatki_wszystkie = df[df['Typ'] == 'Wydatek'].copy()
        liczba_miesiecy = df['Data_Tylko'].dt.to_period('M').nunique() if not df.empty else 1
        
        if not df_wydatki_wszystkie.empty:
            df_srednia_porownanie = df_wydatki_wszystkie.groupby('Kategoria')['Kwota'].sum().reset_index()
            df_srednia_porownanie['Kwota'] = df_srednia_porownanie['Kwota'] / max(1, liczba_miesiecy)
            df_srednia_porownanie['Okres'] = 'Średnia'
        else:
            df_srednia_porownanie = pd.DataFrame(columns=['Kategoria', 'Kwota', 'Okres'])
            
        df_porownanie = pd.concat([df_srednia_porownanie, df_poprzedni_wyd_copy, df_wybrany_wyd_copy], ignore_index=True)

        if ukryj_stale and not df_porownanie.empty:
            df_porownanie = df_porownanie[df_porownanie['Kategoria'] != 'KOSZTY STAŁE'].copy()
        
        if not df_porownanie.empty:
            df_porownanie_grouped = df_porownanie.groupby(['Okres', 'Kategoria'])['Kwota'].sum().reset_index()
            
            df_sort_base = df_wybrany_wyd_copy[df_wybrany_wyd_copy['Kategoria'] != 'KOSZTY STAŁE'] if ukryj_stale else df_wybrany_wyd_copy
            sort_porownanie = df_sort_base.groupby('Kategoria')['Kwota'].sum().sort_values(ascending=False).index.tolist()
            missing_cats = [c for c in df_porownanie_grouped['Kategoria'].unique() if c not in sort_porownanie]
            sort_porownanie.extend(missing_cats)
            
            okres_kolejnosc = [nazwa_miesiaca, nazwa_poprzedniego, 'Średnia']
            okres_kolory = ['#38bdf8', '#94a3b8', '#f59e0b']
            wysokosc_porownania = max(360, len(sort_porownanie) * 52)
            
            bars_compare = alt.Chart(df_porownanie_grouped).mark_bar(cornerRadiusEnd=3).encode(
                y=alt.Y(
                    'Kategoria:N',
                    sort=sort_porownanie,
                    title=None,
                    scale=alt.Scale(paddingInner=0.25),
                    axis=alt.Axis(labelOverlap=False, labelLimit=180)
                ),
                yOffset=alt.YOffset('Okres:N', sort=okres_kolejnosc, scale=alt.Scale(domain=okres_kolejnosc)),
                x=alt.X('Kwota:Q', title='PLN'),
                color=alt.Color(
                    'Okres:N',
                    scale=alt.Scale(domain=okres_kolejnosc, range=okres_kolory),
                    sort=okres_kolejnosc,
                    legend=alt.Legend(title=None, orient='top')
                ),
                tooltip=[
                    alt.Tooltip('Kategoria:N', title='Kategoria'),
                    alt.Tooltip('Okres:N', title='Okres'),
                    alt.Tooltip('Kwota:Q', title='PLN', format='.2f')
                ]
            ).properties(height=wysokosc_porownania)
            st.altair_chart(bars_compare, use_container_width=True)
        else:
            st.info("Brak danych do porównania z poprzednim miesiącem.")

        if aktywny_miesiac_start >= KAUCJA_START:
            st.divider()
            st.markdown("**Kaucje w tym miesiącu**")
            k_wyd_m = df_wybrany_wydatki[df_wybrany_wydatki['Kategoria'] == 'KAUCJA']['Kwota'].sum()
            k_zwr_m = df_wybrany_wplywy[df_wybrany_wplywy['Kategoria'] == 'ZWROT KAUCJI']['Kwota'].sum()
            if k_wyd_m == 0 and k_zwr_m == 0:
                st.info("Brak operacji kaucjowych w tym miesiącu.")
            else:
                k_bil_m = k_zwr_m - k_wyd_m
                km1, km2, km3 = st.columns(3)
                km1.metric("Wydane", f"{k_wyd_m:.2f} PLN")
                km2.metric("Odzyskane", f"{k_zwr_m:.2f} PLN")
                km3.metric("Bilans kaucji", f"{k_bil_m:.2f} PLN")

    render_miesiac()


# ------------------------------------------
# WIDOK 3: WSZYSTKIE WYDATKI / CAŁA HISTORIA (FRAGMENT)
# ------------------------------------------
elif widok == "📊 Wszystkie":
    @st.fragment
    def render_wszystkie():
        df = fetch_data()
        if df.empty:
            st.info("Dodaj pierwszą transakcję, żeby zobaczyć podsumowanie całości.")
            return

        df_wydatki_wszystkie = df[df['Typ'] == 'Wydatek'].copy()
        df_wplywy_wszystkie = df[df['Typ'] == 'Wpływ'].copy()
        liczba_miesiecy = df['Data_Tylko'].dt.to_period('M').nunique()

        suma_wydatkow_all = df_wydatki_wszystkie['Kwota'].sum()
        suma_wplywow_all = df_wplywy_wszystkie['Kwota'].sum()
        bilans_all = suma_wplywow_all - suma_wydatkow_all
        data_min = df['Data_Tylko'].min().strftime('%d.%m.%Y')
        data_max = df['Data_Tylko'].max().strftime('%d.%m.%Y')

        st.caption(f"Cała historia: {data_min} – {data_max} ({liczba_miesiecy} msc)")
        m1, m2, m3 = st.columns(3)
        m1.metric("Bilans całkowity", f"{bilans_all:.2f} PLN")
        m2.metric("Wpływy łącznie", f"{suma_wplywow_all:.2f} PLN")
        m3.metric("Wydatki łącznie", f"{suma_wydatkow_all:.2f} PLN")

        st.divider()

        df_trend = df.copy()
        df_trend['Okres'] = df_trend['Data_Tylko'] - pd.to_timedelta(df_trend['Data_Tylko'].dt.day - 1, unit='D')
        x_format = '%m.%Y'
        x_title = 'Miesiąc'
        wygładzanie_span = 3

        df_cf = df_trend.copy()
        df_cf['Wartość'] = df_cf.apply(lambda x: x['Kwota'] if x['Typ'] == 'Wpływ' else -x['Kwota'], axis=1)
        df_cf_grouped = df_cf.groupby(['Okres', 'Typ'])['Wartość'].sum().reset_index()
        
        df_kat = df_trend[df_trend['Typ'] == 'Wydatek'].copy()
        df_kat_grouped = df_kat.groupby(['Okres', 'Kategoria'])['Kwota'].sum().reset_index()

        st.markdown("**Cashflow (Wpływy vs Wydatki)**")
        bars_cf = alt.Chart(df_cf_grouped).mark_bar(size=20).encode(
            x=alt.X('yearmonth(Okres):O', title=x_title, axis=alt.Axis(format=x_format, labelAngle=-45)),
            y=alt.Y('Wartość:Q', title='PLN'),
            color=alt.Color('Typ:N', scale=alt.Scale(domain=['Wpływ', 'Wydatek'], range=['#2ecc71', '#e74c3c']), legend=alt.Legend(title=None, orient="bottom")),
            tooltip=[alt.Tooltip('Okres:T', format=x_format, title='Miesiąc'), alt.Tooltip('Typ:N', title='Rodzaj'), alt.Tooltip('Wartość:Q', title='PLN', format='.2f')]
        )
        st.altair_chart(bars_cf, use_container_width=True)

        st.write("")
        st.markdown("**Struktura wydatków w czasie**")
        if not df_kat_grouped.empty and df_kat_grouped['Kwota'].sum() > 0:
            bars_kat = alt.Chart(df_kat_grouped).mark_bar(size=20).encode(
                x=alt.X('yearmonth(Okres):O', title=x_title, axis=alt.Axis(format=x_format, labelAngle=-45)),
                y=alt.Y('Kwota:Q', title='PLN'),
                color=alt.Color('Kategoria:N', scale=PALETA_KATEGORII, legend=alt.Legend(title=None, orient="bottom", columns=2)),
                tooltip=[alt.Tooltip('Okres:T', format=x_format, title='Miesiąc'), alt.Tooltip('Kategoria:N', title='Kategoria'), alt.Tooltip('Kwota:Q', title='PLN', format='.2f')]
            )
            
            df_line = df_kat_grouped.groupby('Okres')['Kwota'].sum().reset_index()
            df_line['Trend'] = df_line['Kwota'].ewm(span=wygładzanie_span, adjust=False).mean()
            line_kat = alt.Chart(df_line).mark_line(color='#3498db', size=3, interpolate='monotone').encode(
                x=alt.X('yearmonth(Okres):O'),
                y=alt.Y('Trend:Q')
            )
            st.altair_chart((bars_kat + line_kat).properties(height=380), use_container_width=True)
        else:
            st.info("Brak wydatków w tym widoku.")

        st.divider()
        st.markdown("**Średnie miesięczne wydatki wg kategorii (cała historia)**")
        
        if not df_wydatki_wszystkie.empty:
            df_srednie = df_wydatki_wszystkie.groupby('Kategoria')['Kwota'].sum().reset_index()
            df_srednie['Średnia'] = df_srednie['Kwota'] / max(1, liczba_miesiecy)
            
            df_srednie = df_srednie.sort_values(by='Średnia', ascending=False)
            sort_order_srednie = df_srednie['Kategoria'].tolist()

            bars_avg = alt.Chart(df_srednie).mark_bar(cornerRadiusEnd=4).encode(
                x=alt.X('Średnia:Q', title='Średnio PLN / miesiąc', axis=alt.Axis(labels=False, ticks=False)),
                y=alt.Y('Kategoria:N', sort=sort_order_srednie, title=None),
                color=alt.Color('Kategoria:N', scale=PALETA_KATEGORII, legend=None),
                tooltip=[
                    alt.Tooltip('Kategoria:N', title='Kategoria'),
                    alt.Tooltip('Średnia:Q', title='Średnio (PLN/msc)', format='.2f'),
                    alt.Tooltip('Kwota:Q', title='Łącznie (PLN)', format='.2f')
                ]
            )
            
            text_avg = bars_avg.mark_text(
                align='left',
                baseline='middle',
                dx=5,
                color='white'
            ).encode(
                text=alt.Text('Średnia:Q', format='.2f')
            )
            
            st.altair_chart((bars_avg + text_avg).properties(height=alt.Step(35)), use_container_width=True)
            
            df_uzywki = df_wydatki_wszystkie[df_wydatki_wszystkie['Kategoria'].isin(['ALKOHOL', 'SNUSY'])]
            if not df_uzywki.empty:
                suma_uzywki = df_uzywki['Kwota'].sum()
                srednia_uzywki = suma_uzywki / max(1, liczba_miesiecy)
                st.info(f"🚬 **Używki (Alkohol + Snusy):** Średnio wydajesz na nie **{srednia_uzywki:.2f} PLN** miesięcznie (łącznie **{suma_uzywki:.2f} PLN**).")
        else:
            st.info("Brak wydatków do podsumowania.")

        # --- PODSUMOWANIE KAUCJI (OD 01.01.2027) ---
        st.divider()
        st.markdown("**Podsumowanie kaucji (od 01.01.2027)**")

        df_kaucja_all = df[df['Data_Tylko'] >= KAUCJA_START].copy()
        df_kaucja_wyd = df_kaucja_all[(df_kaucja_all['Typ'] == 'Wydatek') & (df_kaucja_all['Kategoria'] == 'KAUCJA')].copy()
        df_kaucja_zwr = df_kaucja_all[(df_kaucja_all['Typ'] == 'Wpływ') & (df_kaucja_all['Kategoria'] == 'ZWROT KAUCJI')].copy()

        df_kaucja_przed = df[df['Data_Tylko'] < KAUCJA_START]
        n_wyd_przed = len(df_kaucja_przed[(df_kaucja_przed['Typ'] == 'Wydatek') & (df_kaucja_przed['Kategoria'] == 'KAUCJA')])
        n_zwr_przed = len(df_kaucja_przed[(df_kaucja_przed['Typ'] == 'Wpływ') & (df_kaucja_przed['Kategoria'] == 'ZWROT KAUCJI')])

        if df_kaucja_wyd.empty and df_kaucja_zwr.empty:
            if dzisiaj < KAUCJA_START:
                st.info("Podsumowanie kaucji startuje od 01.01.2027 — wcześniejsze wpisy nie są tu wliczane.")
            else:
                st.info("Brak wpisów KAUCJA lub ZWROT KAUCJI od 01.01.2027.")
        else:
            zaplacono_kaucje = df_kaucja_wyd['Kwota'].sum()
            odzyskano_kaucje = df_kaucja_zwr['Kwota'].sum()
            saldo_kaucji = odzyskano_kaucje - zaplacono_kaucje

            k1, k2, k3 = st.columns(3)
            k1.metric("Wydane kaucje", f"{zaplacono_kaucje:.2f} PLN")
            k2.metric("Odzyskane kaucje", f"{odzyskano_kaucje:.2f} PLN")
            k3.metric("Bilans kaucji", f"{saldo_kaucji:.2f} PLN")

            if zaplacono_kaucje > 0:
                zwrot_pct = (odzyskano_kaucje / zaplacono_kaucje) * 100
                st.progress(
                    min(max(odzyskano_kaucje / zaplacono_kaucje, 0.0), 1.0),
                    text=f"Odzyskano {odzyskano_kaucje:.2f} / {zaplacono_kaucje:.2f} PLN ({zwrot_pct:.1f}%)"
                )

            czesci_k = []
            if not df_kaucja_wyd.empty:
                df_k_wyd_m = df_kaucja_wyd.copy()
                df_k_wyd_m['Miesiąc'] = df_k_wyd_m['Data_Tylko'] - pd.to_timedelta(df_k_wyd_m['Data_Tylko'].dt.day - 1, unit='D')
                df_k_wyd_m['Rodzaj'] = 'Wydane (KAUCJA)'
                czesci_k.append(df_k_wyd_m)
            if not df_kaucja_zwr.empty:
                df_k_zwr_m = df_kaucja_zwr.copy()
                df_k_zwr_m['Miesiąc'] = df_k_zwr_m['Data_Tylko'] - pd.to_timedelta(df_k_zwr_m['Data_Tylko'].dt.day - 1, unit='D')
                df_k_zwr_m['Rodzaj'] = 'Odzyskane (ZWROT KAUCJI)'
                czesci_k.append(df_k_zwr_m)

            df_k_wykres = pd.concat(czesci_k, ignore_index=True)
            df_k_grouped = df_k_wykres.groupby(['Miesiąc', 'Rodzaj']).agg(
                Kwota=('Kwota', 'sum'),
                Liczba=('Kwota', 'count')
            ).reset_index()

            k_kolejnosc = ['Wydane (KAUCJA)', 'Odzyskane (ZWROT KAUCJI)']
            k_kolory = ['#e74c3c', '#2ecc71']

            bars_kaucja = alt.Chart(df_k_grouped).mark_bar(cornerRadiusEnd=3).encode(
                x=alt.X('yearmonth(Miesiąc):O', title='Miesiąc', axis=alt.Axis(format='%m.%Y', labelAngle=-45)),
                xOffset=alt.XOffset('Rodzaj:N', sort=k_kolejnosc, scale=alt.Scale(domain=k_kolejnosc)),
                y=alt.Y('Kwota:Q', title='PLN'),
                color=alt.Color(
                    'Rodzaj:N',
                    scale=alt.Scale(domain=k_kolejnosc, range=k_kolory),
                    sort=k_kolejnosc,
                    legend=alt.Legend(title=None, orient='top')
                ),
                tooltip=[
                    alt.Tooltip('Miesiąc:T', format='%m.%Y', title='Miesiąc'),
                    alt.Tooltip('Rodzaj:N', title='Rodzaj'),
                    alt.Tooltip('Kwota:Q', title='PLN', format='.2f'),
                    alt.Tooltip('Liczba:Q', title='Liczba wpisów')
                ]
            ).properties(height=280)
            st.altair_chart(bars_kaucja, use_container_width=True)

        if n_wyd_przed + n_zwr_przed > 0:
            st.caption(f"Pominięto wpisy sprzed 01.01.2027: {n_wyd_przed} wyd., {n_zwr_przed} zwr.")

        st.divider()
        st.markdown("**Prognoza wydatków na kolejne miesiące**")
        
        if not df_wydatki_wszystkie.empty:
            df_prog = df_wydatki_wszystkie.copy()
            df_prog['Miesiąc'] = df_prog['Data_Tylko'] - pd.to_timedelta(df_prog['Data_Tylko'].dt.day - 1, unit='D')
            df_mies = df_prog.groupby('Miesiąc')['Kwota'].sum().reset_index()

            if len(df_mies) >= 2:
                x = np.arange(len(df_mies))
                y = df_mies['Kwota'].values
                wspolczynniki = np.polyfit(x, y, 1)
                funkcja_trendu = np.poly1d(wspolczynniki)

                ostatni_mies = df_mies['Miesiąc'].max()
                przyszle_miesiace = [ostatni_mies + pd.DateOffset(months=1), ostatni_mies + pd.DateOffset(months=2)]
                x_przyszlosc = np.arange(len(df_mies), len(df_mies) + 2)
                y_przyszlosc = np.maximum(funkcja_trendu(x_przyszlosc), 0)

                df_hist = df_mies.copy()
                df_hist['Typ'] = 'Historia (Suma miesięczna)'
                
                df_przyszlosc = pd.DataFrame({
                    'Miesiąc': przyszle_miesiace,
                    'Kwota': y_przyszlosc,
                    'Typ': 'Prognoza (Kolejne miesiące)'
                })

                df_wykres_prognoza = pd.concat([df_hist, df_przyszlosc])
                
                df_trend_line = df_wykres_prognoza.copy()
                df_trend_line['Trend'] = np.maximum(funkcja_trendu(np.arange(len(df_trend_line))), 0)

                if wspolczynniki[0] > 10:
                    werdykt = "📈 **Kierunek:** Wzrostowy. Wydajesz z miesiąca na miesiąc coraz więcej."
                    kolor_linii = '#e74c3c'
                elif wspolczynniki[0] < -10:
                    werdykt = "📉 **Kierunek:** Spadkowy. Tendencja jest zniżkowa, ucinasz koszty."
                    kolor_linii = '#2ecc71'
                else:
                    werdykt = "➡️ **Kierunek:** Stabilny. Twoje łączne wydatki trzymają równy poziom."
                    kolor_linii = '#f1c40f'

                st.write(werdykt)

                bars_prog = alt.Chart(df_wykres_prognoza).mark_bar(size=20).encode(
                    x=alt.X('yearmonth(Miesiąc):O', title='Miesiąc', axis=alt.Axis(format='%m.%Y', labelAngle=-45)),
                    y=alt.Y('Kwota:Q', title='PLN'),
                    color=alt.Color('Typ:N', scale=alt.Scale(domain=['Historia (Suma miesięczna)', 'Prognoza (Kolejne miesiące)'], range=['#3498db', '#bdc3c7']), legend=alt.Legend(title=None, orient="bottom")),
                    tooltip=[alt.Tooltip('Miesiąc:T', format='%m.%Y', title='Miesiąc'), alt.Tooltip('Typ:N', title='Rodzaj'), alt.Tooltip('Kwota:Q', title='PLN', format='.2f')]
                )

                line_prog = alt.Chart(df_trend_line).mark_line(size=3, strokeDash=[5, 5], color=kolor_linii).encode(
                    x=alt.X('yearmonth(Miesiąc):O'),
                    y=alt.Y('Trend:Q')
                )

                st.altair_chart((bars_prog + line_prog).properties(height=350), use_container_width=True)
            else:
                st.info("Potrzebujesz co najmniej dwóch miesięcy historii (z wpisami), żeby wyliczyć sensowny trend miesięczny.")
        else:
            st.info("Brak danych do prognozy.")

    render_wszystkie()
