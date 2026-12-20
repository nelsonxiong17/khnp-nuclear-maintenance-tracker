"""Daily KHNP maintenance snapshot and comparison (adapted from Nelson Xiong's scraper)."""
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import re
import tempfile

import pandas as pd
import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

OUTPUT_DIR = Path(__file__).resolve().parent / 'Outputs'
URL = 'https://npp.khnp.co.kr/ON00400400200500{}'
DATA_COLUMNS = ['unit_name', 'start_date', 'end_date', 'scrape_date']
FILE_RE = re.compile(r'KHNP_maintenance_(\d{8})\.xlsx')
UNIT_MAP = {'고리1호기': 'Kori 1', '고리2호기': 'Kori 2', '고리3호기': 'Kori 3', '고리4호기': 'Kori 4', '신고리1호기': 'Shin Kori 1', '신고리2호기': 'Shin Kori 2', '한빛1호기': 'Hanbit 1', '한빛2호기': 'Hanbit 2', '한빛3호기': 'Hanbit 3', '한빛4호기': 'Hanbit 4', '한빛5호기': 'Hanbit 5', '한빛6호기': 'Hanbit 6', '월성1호기': 'Wolsong 1', '월성2호기': 'Wolsong 2', '월성3호기': 'Wolsong 3', '월성4호기': 'Wolsong 4', '신월성1호기': 'Shin Wolsong 1', '신월성2호기': 'Shin Wolsong 2', '한울1호기': 'Hanul 1', '한울2호기': 'Hanul 2', '한울3호기': 'Hanul 3', '한울4호기': 'Hanul 4', '한울5호기': 'Hanul 5', '한울6호기': 'Hanul 6', '신한울1호기': 'Shin Hanul 1', '신한울2호기': 'Shin Hanul 2', '새울1호기': 'Saeul 1', '새울2호기': 'Saeul 2'}


def normalise_name(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Invalid reactor name: {value!r}')
    return re.sub(r'\s+', '', value)


def normalise_date(value):
    if pd.isna(value) or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, (datetime, date)):
        return value.strftime('%Y.%m.%d')
    value = re.sub(r'\s+', '', str(value)).strip('.')
    if not re.fullmatch(r'\d{4}\.\d{1,2}\.\d{1,2}', value):
        raise ValueError(f'Unexpected maintenance date: {value!r}')
    return datetime.strptime(value, '%Y.%m.%d').strftime('%Y.%m.%d')


def make_session():
    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
    retry = Retry(total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=['GET'])
    session.mount('https://', HTTPAdapter(max_retries=retry))
    return session


def parse_page(html, scrape_date):
    soup = BeautifulSoup(html, 'html.parser')
    data = []
    for table in soup.find_all('div', class_=lambda x: x and 'table-type01' in x):
        for row in table.find_all('tr'):
            cells = row.find_all('td')
            if len(cells) < 2:
                continue
            unit = normalise_name(cells[0].get_text(strip=True))
            period = cells[1].get_text(strip=True)
            if '없습니다' in period:
                start = end = None
            else:
                parts = period.split('~')
                if len(parts) != 2:
                    raise ValueError(f'Unrecognised maintenance period for {unit}: {period!r}')
                start, end = map(normalise_date, parts)
                if not start or not end or start > end:
                    raise ValueError(f'Invalid maintenance period for {unit}: {period!r}')
            data.append(dict(unit_name=unit, start_date=start, end_date=end, scrape_date=scrape_date))
    if not data:
        raise ValueError('No reactor rows found; KHNP HTML may have changed.')
    return data


def scrape_khnp_page(session, menu_code, scrape_date):
    url = URL.format(menu_code)
    response = session.get(url, timeout=(15, 45))
    response.raise_for_status()
    rows = parse_page(response.content, scrape_date)
    print(f'Page {menu_code}: {len(rows)} rows ({url})', flush=True)
    return rows


def clean_snapshot(df):
    df = df[DATA_COLUMNS].copy()
    df['unit_name'] = df['unit_name'].map(normalise_name)
    for col in ['start_date', 'end_date']:
        df[col] = df[col].map(normalise_date)
    df = df.drop_duplicates().reset_index(drop=True)
    if df.empty:
        raise ValueError('Empty snapshot; refusing to write output.')
    if df['unit_name'].duplicated().any():
        dupes = df.loc[df['unit_name'].duplicated(keep=False), 'unit_name'].unique()
        raise ValueError(f'Multiple distinct rows for reactor(s): {list(dupes)}. Review KHNP data before comparison.')
    for row in df.itertuples(index=False):
        if bool(row.start_date) != bool(row.end_date) or (row.start_date and row.start_date > row.end_date):
            raise ValueError(f'Invalid date range in snapshot for {row.unit_name}')
    return df


def previous_file(folder, today):
    """Choose the greatest valid filename date strictly earlier than today's SGT date."""
    candidates = []
    for path in folder.glob('KHNP_maintenance_*.xlsx'):
        match = FILE_RE.fullmatch(path.name)
        if not match:
            continue
        try:
            day = datetime.strptime(match.group(1), '%Y%m%d').date()
        except ValueError:
            continue
        if day < today:
            candidates.append((day, path))
    return max(candidates, default=(None, None), key=lambda item: item[0])[1]


def compare(current, previous):
    current = clean_snapshot(current)
    previous = clean_snapshot(previous)
    merged = current.merge(previous[['unit_name', 'start_date', 'end_date']], on='unit_name',
                           how='outer', suffixes=('', '_prev'), indicator=True, validate='one_to_one')
    out = merged[['unit_name', 'start_date_prev', 'end_date_prev', 'start_date', 'end_date']].copy()
    out.insert(1, 'unit_name_eng', out['unit_name'].map(UNIT_MAP))
    # Missing vs missing is unchanged; missing vs date is a real change.
    for c in ['start_date', 'end_date']:
        out[c] = out[c].where(out[c].notna(), None)
        out[c + '_prev'] = out[c + '_prev'].where(out[c + '_prev'].notna(), None)
    start_changed = out['start_date'].fillna('').ne(out['start_date_prev'].fillna(''))
    end_changed = out['end_date'].fillna('').ne(out['end_date_prev'].fillna(''))
    out['has_changed'] = start_changed | end_changed | merged['_merge'].ne('both')
    for col in ['start_date_change', 'end_date_change', 'total_days_changed']:
        out[col] = pd.Series(pd.NA, index=out.index, dtype='Int64')
    def dt(col):
        return pd.to_datetime(out[col], format='%Y.%m.%d')
    start_delta = (dt('start_date_prev') - dt('start_date')).dt.days
    end_delta = (dt('end_date') - dt('end_date_prev')).dt.days
    mask = out['has_changed'] & merged['_merge'].eq('both')
    out.loc[mask, 'start_date_change'] = start_delta[mask].astype('Int64')
    out.loc[mask, 'end_date_change'] = end_delta[mask].astype('Int64')
    out.loc[mask, 'total_days_changed'] = (start_delta + end_delta)[mask].astype('Int64')
    out['change_type'] = 'unchanged'
    out.loc[out['has_changed'], 'change_type'] = 'dates_revised'
    out.loc[mask & out['start_date_prev'].isna() & out['start_date'].notna(), 'change_type'] = 'maintenance_added'
    out.loc[mask & out['start_date_prev'].notna() & out['start_date'].isna(), 'change_type'] = 'maintenance_removed'
    out.loc[merged['_merge'].eq('left_only'), 'change_type'] = 'reactor_added'
    out.loc[merged['_merge'].eq('right_only'), 'change_type'] = 'reactor_missing'
    return out


def write_snapshot(folder, today, current):
    folder.mkdir(parents=True, exist_ok=True)
    current = clean_snapshot(current)
    prior = previous_file(folder, today)
    output = folder / f'KHNP_maintenance_{today:%Y%m%d}.xlsx'
    comparison = None
    if prior:
        previous = pd.read_excel(prior, sheet_name='data', dtype={'unit_name': str})
        comparison = compare(current, previous)

        changed_count = int(comparison['has_changed'].sum())
        print(f'Comparing with {prior.name}: {changed_count} changed rows.')

        if changed_count == 0:
            print('No maintenance changes detected. Skipping file creation.')
            return None
    else:
        print('No earlier workbook: creating first baseline.')
    # Write in the same directory and replace atomically only after success.
    with tempfile.NamedTemporaryFile(dir=folder, suffix='.xlsx', delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with pd.ExcelWriter(temporary, engine='openpyxl') as writer:
            current.to_excel(writer, index=False, sheet_name='data')
            if comparison is not None:
                comparison.to_excel(writer, index=False, sheet_name='comparison')
            for ws in writer.sheets.values():
                ws.freeze_panes = 'A2'
                ws.auto_filter.ref = ws.dimensions
                for col in ws.columns:
                    width = max(len(str(cell.value or '')) for cell in col)
                    ws.column_dimensions[col[0].column_letter].width = min(34, max(14, width + 3))
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(f'Saved {output}')
    return output


def main():
    today = datetime.now(ZoneInfo('Asia/Singapore')).date()
    rows = []
    with make_session() as session:
        for code in range(1, 6):
            rows.extend(scrape_khnp_page(session, code, today.isoformat()))
    current = pd.DataFrame(rows, columns=DATA_COLUMNS)
    write_snapshot(OUTPUT_DIR, today, current)


if __name__ == '__main__':
    main()
