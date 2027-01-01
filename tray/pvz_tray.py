# -*- coding: utf-8 -*-
"""
Трей-программа учёта рабочего времени на ПВЗ.

Одна и та же программа собирается в два разных .exe:
  * PVZ-WB.exe   — только Wildberries (для компьютера WB)
  * PVZ-Ozon.exe — только Ozon (для компьютера Ozon)

Как это работает:
  * Программа запускается при входе в Windows и живёт в трее.
  * В 07:00 (или при первом включении компьютера после 07:00) она
    открывается сама. Если в этот день уже открывалась — второй раз
    в этот день не всплывает, даже после перезагрузки компьютера.
  * Сотрудник выбирает, кто он, — окно сворачивается в трей.
  * Из трея открывается форма ввода времени: дата берётся
    сегодняшняя с компьютера, выбирается только начало и конец.
  * Короткие смены: меньше 2 часов — предупреждение «подозрительно
    мало, похоже на попытку обмануть» + подтверждение удержанием
    кнопки 10 секунд; 1 час и меньше — сохранить нельзя.
  * Сохранение автоматически записывает смену в data.json на
    GitHub, и сайт показывает её без каких-либо действий.

Настройки этого компьютера (токен GitHub и т.п.) хранятся в
%LOCALAPPDATA%\\PVZ\\config.json и никогда не попадают в репозиторий.
"""

import base64
import copy
import json
import math
import os
import queue
import random
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except Exception:  # на рабочем компьютере tkinter есть в составе Python
    tk = None
    ttk = None
    messagebox = None


def _enable_dpi_awareness():
    '''Windows: заявить, что программа понимает высокое разрешение экрана.

    Без этого при масштабе экрана 125/150% Windows растягивает окно как
    картинку — весь текст выглядит мыльным. Вызывается при импорте модуля,
    до создания любого окна.'''
    if os.name != 'nt':
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)   # per-monitor (Windows 8.1+)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()        # запасной путь
    except Exception:
        pass


_enable_dpi_awareness()


def _detect_ui_scale():
    '''Коэффициент масштаба экрана: 1.0 при 100%, 1.25 при 125%, 1.5 при 150%.

    Программа сама подстраивает размер окна и шрифтов под масштаб, чтобы
    весь текст был виден сразу, без ручного растягивания окна.'''
    if os.name != 'nt':
        return 1.0
    try:
        import ctypes
        dpi = 0
        try:
            dpi = ctypes.windll.user32.GetDpiForSystem()
        except Exception:
            pass
        if not dpi:
            hdc = ctypes.windll.user32.GetDC(0)
            try:
                dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)   # LOGPIXELSX
            finally:
                ctypes.windll.user32.ReleaseDC(0, hdc)
        if dpi and dpi > 96:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0


_UI_SCALE = _detect_ui_scale()

# ---------------------------------------------------------------------------
# Настройки (можно менять под себя)
# ---------------------------------------------------------------------------
SHOW_HOUR = 7                 # окно открывается в 07:00
BLOCK_MINUTES = 60            # 1 час и меньше — сохранить смену нельзя
SUSPICIOUS_MINUTES = 120      # меньше 2 часов — «подозрительно мало» + 10 секунд подтверждения
CONFIRM_SECONDS = 10          # сколько секунд удерживать кнопку подтверждения
CHECK_INTERVAL = 15           # секунд: как часто проверять «пора ли открываться»
FULL_SHIFT_MINUTES = 720      # 12 часов — базовая смена
MAX_SHIFTS_PER_DAY = 2        # максимум смен одного сотрудника в день на пункте

# Цвета сайта (index.html): фон, карточки, кнопки, бейджи пунктов
SITE_BG = '#f1f5f4'
CARD_BG = '#ffffff'
CARD_BORDER = '#eef2f1'
INK = '#0f172a'
MUTED = '#64748b'
GREEN = '#047857'
GREEN_DARK = '#065f46'
GREEN_DEEP = '#064e3b'
GREEN_SOFT = '#ecfdf5'
INPUT_BG = '#f8fafc'
INPUT_BORDER = '#e2e8f0'
GRAY_BG = '#f1f5f9'
WARN_BG = '#fffbeb'
WARN_FG = '#78350f'
WARN_BORDER = '#fcd34d'
ERR_BG = '#fff1f2'
ERR_FG = '#9f1239'
ERR_BORDER = '#fda4af'
POINT_BADGE = {
    'wb':   {'bg': '#fae8ff', 'fg': '#a21caf'},
    'ozon': {'bg': '#dbeafe', 'fg': '#1d4ed8'},
}
HERO_STOPS = [(6, 78, 59), (6, 95, 70), (15, 118, 110)]  # #064e3b -> #065f46 -> #0f766e


def make_button(parent, text, command, kind='primary', size=12, **kw):
    """Кнопка в стиле сайта: primary — зелёная, outline — белая с зелёной рамкой, gray — серая."""
    styles = {
        'primary': dict(bg=GREEN, fg='#ffffff', activebackground=GREEN_DARK, activeforeground='#ffffff',
                        disabledforeground='#a7f3d0'),
        'outline': dict(bg='#ffffff', fg=GREEN_DARK, activebackground=GREEN_SOFT, activeforeground=GREEN_DARK,
                        disabledforeground='#94a3b8'),
        'gray': dict(bg=GRAY_BG, fg='#334155', activebackground='#e2e8f0', activeforeground='#1e293b',
                     disabledforeground='#94a3b8'),
    }
    st = dict(styles.get(kind, styles['primary']))
    st.update(kw)
    return tk.Button(parent, text=text, command=command, font=('Segoe UI', size, 'bold'),
                     relief='flat', bd=0, padx=int(16 * _UI_SCALE), pady=int(8 * _UI_SCALE), cursor='hand2', **st)
SECRET_LETTERS = ('z', 'я')   # секретная клавиша: Z в английской раскладке = Я в русской
SECRET_PRESSES = 3            # нажать секретную букву подряд столько раз — открыть настройки
SECRET_WINDOW = 2.0           # секунд между нажатиями, иначе счётчик сбрасывается

POINT = ''  # выставляют обёртки pvz_wb_main.py / pvz_ozon_main.py (или аргумент --point)

POINT_INFO = {
    'wb':   {'label': 'Wildberries', 'short': 'WB',   'color': '#6d28d9', 'default_pay': 2000, 'port': 49261},
    'ozon': {'label': 'Ozon',        'short': 'OZON', 'color': '#005bff', 'default_pay': 1500, 'port': 49262},
}

APP_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PVZ')
CONFIG_FILE = os.path.join(APP_DIR, 'config.json')
STATE_FILE = os.path.join(APP_DIR, 'state.json')
CACHE_FILE = os.path.join(APP_DIR, 'cache.json')
PENDING_FILE = os.path.join(APP_DIR, 'pending.json')
LOG_FILE = os.path.join(APP_DIR, 'error.log')

DEFAULT_CONFIG = {
    'point': '',
    'owner': 'leontovbas26-code',
    'repo': 'salary-calculation',
    'branch': 'main',
    'token': '',
}
DEFAULT_STATE = {'lastShownDate': '', 'employeeId': ''}

WEEKDAYS_RU = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье']


# ---------------------------------------------------------------------------
# Чистая логика (без сети и без окон) — её тестируем отдельно
# ---------------------------------------------------------------------------
def parse_hm(text):
    """'9', '9:5', '09:05' -> минуты от полуночи или None."""
    if text is None:
        return None
    t = str(text).strip()
    if not t:
        return None
    if ':' in t:
        parts = t.split(':')
        if len(parts) != 2:
            return None
        try:
            h = int(parts[0].strip())
            m = int(parts[1].strip())
        except ValueError:
            return None
    else:
        try:
            h = int(t)
            m = 0
        except ValueError:
            return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return h * 60 + m


def fmt_hm(minutes):
    return '%02d:%02d' % (minutes // 60, minutes % 60)


def shift_minutes(start_min, end_min):
    """Длительность смены в минутах; конец раньше начала — смена через полночь."""
    diff = end_min - start_min
    if diff <= 0:
        diff += 1440
    return diff


def classify_duration(minutes):
    """'block' — нельзя сохранять; 'suspicious' — нужно подтверждение; 'ok' — обычная смена."""
    if minutes <= BLOCK_MINUTES:
        return 'block'
    if minutes < SUSPICIOUS_MINUTES:
        return 'suspicious'
    return 'ok'


def fmt_duration(minutes):
    h, m = divmod(minutes, 60)
    if h and m:
        return '%d ч %02d мин' % (h, m)
    if h:
        return '%d ч' % h
    return '%d мин' % m


def pay_preview(base_pay, minutes):
    """Зарплата за фактическое время — так же, как на сайте (half-up)."""
    return int(math.floor(base_pay * minutes / FULL_SHIFT_MINUTES + 0.5))


def money(n):
    s = '{:,}'.format(int(round(n))).replace(',', ' ')
    return s + ' ₽'


def today_str(now_dt=None):
    return (now_dt or datetime.now()).strftime('%Y-%m-%d')


def should_auto_show(now_dt, last_shown_date):
    """Пора ли открываться сейчас: время >= 07:00 и сегодня ещё не открывались."""
    if last_shown_date == now_dt.strftime('%Y-%m-%d'):
        return False
    return (now_dt.hour, now_dt.minute) >= (SHOW_HOUR, 0)


def secret_step(count, last_ts, now_ts, char):
    """Шаг счётчика секретной буквы. Возвращает (count, last_ts, triggered)."""
    ch = (char or '').lower()
    if ch not in SECRET_LETTERS:
        return 0, None, False
    if last_ts is None or now_ts - last_ts > SECRET_WINDOW:
        count = 0
    count += 1
    if count >= SECRET_PRESSES:
        return 0, None, True
    return count, now_ts, False


def today_label(now_dt=None):
    dt = now_dt or datetime.now()
    return '%02d.%02d.%d (%s, сегодня)' % (dt.day, dt.month, dt.year, WEEKDAYS_RU[dt.weekday()])


def now_iso_z():
    dt = datetime.now(timezone.utc)
    return dt.strftime('%Y-%m-%dT%H:%M:%S.') + ('%03dZ' % (dt.microsecond // 1000))


def new_id():
    tail = ''.join(random.choice('abcdefghijklmnopqrstuvwxyz0123456789') for _ in range(8))
    return format(time.time_ns(), 'x')[-8:] + tail


def point_employees(data, point):
    emps = [e for e in (data or {}).get('employees', []) if point in (e.get('points') or [])]
    return sorted(emps, key=lambda e: e.get('name', ''))


def find_employee(data, emp_id):
    for e in (data or {}).get('employees', []):
        if e.get('id') == emp_id:
            return e
    return None


def shift_point_of(emp, shift):
    pt = shift.get('point')
    if pt:
        return pt
    pts = (emp or {}).get('points') or []
    return pts[0] if len(pts) == 1 else ''


def find_shift(data, emp_id, date_str, point):
    """Первая смена сотрудника в этот день на этом пункте (если есть)."""
    lst = day_shifts(data, emp_id, date_str, point)
    return lst[0] if lst else None


def day_shifts(data, emp_id, date_str, point):
    """Все смены сотрудника в этот день на этом пункте, в порядке записи в data.json:
    первая в списке — 1-я смена, вторая — 2-я. Максимум две."""
    emp = find_employee(data, emp_id)
    return [s for s in (data or {}).get('shifts', [])
            if s.get('employeeId') == emp_id and s.get('date') == date_str
            and shift_point_of(emp, s) == point]


def point_base_pay(data, point):
    try:
        return int((data or {}).get('payByPoint', {}).get(point))
    except (TypeError, ValueError):
        return POINT_INFO[point]['default_pay']


def _interval_hm(start_hm, end_hm):
    """Интервал смены в минутах [начало, конец); смена через полночь — конец +1440."""
    s = parse_hm(start_hm)
    e = parse_hm(end_hm)
    if s is None or e is None:
        return None
    if e <= s:
        e += 1440
    return (s, e)


def _intervals_overlap(a, b):
    """Пересекаются ли интервалы; стык встык (конец = началу другого) — не пересечение."""
    return a is not None and b is not None and a[0] < b[1] and b[0] < a[1]


def remove_overlapping_others(data, employee_id, date_str, point, start_hm, end_hm):
    """Удалить смены ДРУГИХ сотрудников на том же пункте в тот же день, которые
    пересекаются по времени с новой сменой. Стык встык не считается пересечением:
    9:00-17:30 и 17:30-21:00 спокойно живут рядом. Возвращает число удалённых."""
    iv = _interval_hm(start_hm, end_hm)
    if iv is None or not data.get('shifts'):
        return 0
    kept = []
    removed = 0
    for sh in data['shifts']:
        if sh.get('employeeId') == employee_id or sh.get('date') != date_str:
            kept.append(sh)
            continue
        other = find_employee(data, sh.get('employeeId'))
        if shift_point_of(other, sh) != point:
            kept.append(sh)
            continue
        if _intervals_overlap(iv, _interval_hm(sh.get('start'), sh.get('end'))):
            removed += 1
            continue
        kept.append(sh)
    if removed:
        data['shifts'] = kept
    return removed


def apply_shift(data, point, employee_id, date_str, start_hm, end_hm, updated_at, slot=1):
    """Вернуть копию данных с записанной (или обновлённой) сменой.

    slot=1 — первая смена дня, slot=2 — вторая (всего не больше двух на пункт в день).
    Вторую можно добавить, только если первая уже есть."""
    if slot not in (1, 2):
        raise ValueError('Номер смены должен быть 1 или 2')
    data = copy.deepcopy(data or {})
    emp = find_employee(data, employee_id)
    if emp is None:
        raise ValueError('Сотрудник не найден в данных на GitHub')
    today_list = day_shifts(data, employee_id, date_str, point)
    if slot == 2 and not today_list:
        raise ValueError('Сначала добавьте первую смену')
    pts = emp.setdefault('points', [])
    if point not in pts:
        pts.append(point)
    shifts = data.setdefault('shifts', [])
    # Новая запись на то же время заменяет пересекающиеся записи других сотрудников
    # (стык встык, например 17:30 -> 17:30, не пересечение и НЕ удаляется)
    remove_overlapping_others(data, employee_id, date_str, point, start_hm, end_hm)
    shifts = data.setdefault('shifts', [])
    existing = today_list[slot - 1] if len(today_list) >= slot else None
    if existing is not None:
        existing['start'] = start_hm
        existing['end'] = end_hm
        if not existing.get('basePay'):
            existing['basePay'] = point_base_pay(data, point)
        # basePay существующей смены не трогаем — как на сайте при правке времени
    else:
        shifts.append({
            'id': new_id(),
            'employeeId': employee_id,
            'date': date_str,
            'start': start_hm,
            'end': end_hm,
            'point': point,
            'basePay': point_base_pay(data, point),
        })
    try:
        data['version'] = max(int(data.get('version', 4)), 4)
    except (TypeError, ValueError):
        data['version'] = 4
    data['updatedAt'] = updated_at
    return data


# ---------------------------------------------------------------------------
# Файлы на этом компьютере
# ---------------------------------------------------------------------------
def load_json_file(path, default):
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            obj = json.load(f)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    return copy.deepcopy(default)


def save_json_file(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _help_dirs():
    dirs = []
    meipass = getattr(sys, '_MEIPASS', '')
    if meipass:
        dirs.append(os.path.join(meipass, 'help'))            # картинки внутри exe
    if getattr(sys, 'frozen', False):
        dirs.append(os.path.join(os.path.dirname(sys.executable), 'help'))  # рядом с exe (установленная версия)
    here = os.path.dirname(os.path.abspath(__file__))
    dirs.append(os.path.join(here, 'help'))                    # рядом с .py при запуске из исходников
    dirs.append(os.path.join(APP_DIR, 'help'))
    dirs.append(os.path.join(os.getcwd(), 'help'))
    return dirs


def find_help_file(filename):
    for base in _help_dirs():
        path = os.path.join(base, filename)
        if os.path.exists(path):
            return path
    return ''


def find_icon_file(point):
    '''Файл иконки окна для этого пункта: icon-wb.ico / icon-ozon.ico.'''
    fname = 'icon-%s.ico' % point
    bases = []
    meipass = getattr(sys, '_MEIPASS', '')
    if meipass:
        bases.append(meipass)                                    # иконка внутри exe
    if getattr(sys, 'frozen', False):
        bases.append(os.path.dirname(sys.executable))            # рядом с exe
    bases.append(os.path.dirname(os.path.abspath(__file__)))     # рядом с .py (исходники)
    bases.append(os.getcwd())
    for base in bases:
        path = os.path.join(base, fname)
        if os.path.exists(path):
            return path
    return ''


def load_pending():
    try:
        with open(PENDING_FILE, 'r', encoding='utf-8-sig') as f:
            obj = json.load(f)
        if isinstance(obj, list):
            return obj
    except Exception:
        pass
    return []


def save_pending(items):
    save_json_file(PENDING_FILE, items)


def log_error(text):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write('[%s] %s\n' % (datetime.now().isoformat(timespec='seconds'), text))
    except Exception:
        pass


# ---------------------------------------------------------------------------
# GitHub (только стандартная библиотека)
# ---------------------------------------------------------------------------
class GitHubError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _http_request(method, url, headers=None, body_bytes=None, timeout=30):
    req = urllib.request.Request(url, data=body_bytes, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


class GitHubClient:
    def __init__(self, owner, repo, branch, token):
        self.owner = owner or DEFAULT_CONFIG['owner']
        self.repo = repo or DEFAULT_CONFIG['repo']
        self.branch = branch or 'main'
        self.token = token or ''

    def _request(self, method, path_with_query, payload=None):
        url = 'https://api.github.com/repos/%s/%s/contents/%s' % (self.owner, self.repo, path_with_query)
        headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'PVZ-Tray'}
        body = None
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        if payload is not None:
            body = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        try:
            status, raw = _http_request(method, url, headers, body)
        except urllib.error.HTTPError as e:
            detail = ''
            try:
                detail = e.read().decode('utf-8', 'replace')[:300]
            except Exception:
                pass
            raise GitHubError(e.code, 'GitHub вернул ошибку %s %s' % (e.code, detail))
        except urllib.error.URLError as e:
            raise GitHubError(0, 'Нет связи с GitHub: %s' % e.reason)
        return json.loads(raw.decode('utf-8'))

    def get_data(self):
        obj = self._request('GET', 'data.json?ref=' + urllib.parse.quote(self.branch))
        content = base64.b64decode(obj.get('content', '')).decode('utf-8')
        return json.loads(content), obj.get('sha', '')

    def put_data(self, data, sha, message):
        payload = {
            'message': message,
            'content': base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1).encode('utf-8')).decode('ascii'),
            'sha': sha,
            'branch': self.branch,
        }
        return self._request('PUT', 'data.json', payload)

    def save_shift(self, point, employee_id, date_str, start_hm, end_hm, message, slot=1):
        """Записать смену; при конфликте версий (409/422) перечитать и повторить."""
        last_err = None
        for attempt in range(3):
            data, sha = self.get_data()
            new_data = apply_shift(data, point, employee_id, date_str, start_hm, end_hm, now_iso_z(), slot=slot)
            try:
                self.put_data(new_data, sha, message)
                return new_data
            except GitHubError as e:
                last_err = e
                if e.status in (409, 422) and attempt < 2:
                    continue
                raise
        raise last_err


def make_icon_image(point, size=64):
    from PIL import Image, ImageDraw
    info = POINT_INFO[point]
    img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = max(2, size // 16)
    d.rounded_rectangle([pad, pad, size - pad, size - pad], radius=size // 5, fill=info['color'])
    lw = max(2, size // 11)
    if point == 'wb':
        pts = [(size * 0.22, size * 0.32), (size * 0.36, size * 0.68), (size * 0.50, size * 0.44),
               (size * 0.64, size * 0.68), (size * 0.78, size * 0.32)]
        d.line(pts, fill='white', width=lw, joint='curve')
    else:
        m = size * 0.28
        d.ellipse([m, m, size - m, size - m], outline='white', width=lw)
    return img


# ---------------------------------------------------------------------------
# Приложение с окном и треем
# ---------------------------------------------------------------------------
class TrayApp:
    def __init__(self, cfg, point):
        self.cfg = cfg
        self.point = point
        self.info = POINT_INFO[point]
        self.state = load_json_file(STATE_FILE, DEFAULT_STATE)
        self.events = queue.Queue()
        self.data = None
        self.tray_icon = None
        self.root = None
        self.frames = {}
        self.current_screen = 'emp'
        self.current_employee_id = self.state.get('employeeId', '')
        self._user_typed_time = False
        self.current_slot = 1
        self.slot_values = {1: ('09:00', '21:00'), 2: ('09:00', '21:00')}
        self.slot_typed = {1: False, 2: False}
        self._secret_count = 0
        self._secret_last = None
        self._instr_mode = 'view'
        self._instr_return = 'shift'
        self._pending_save = None
        self._instr_images = []
        self._confirm_done = False
        self._hold_start_ts = None
        self._hold_job = None
        self._classify = 'ok'
        self._busy = False
        self._state_lock = threading.Lock()
        self._pending_lock = threading.Lock()

    # ----- конфиг/состояние -----
    def gh_client(self):
        return GitHubClient(self.cfg.get('owner'), self.cfg.get('repo'), self.cfg.get('branch'), self.cfg.get('token'))

    def save_state(self):
        with self._state_lock:
            save_json_file(STATE_FILE, self.state)

    def set_status(self, text, kind='info'):
        if getattr(self, 'status_var', None) is not None:
            self.status_var.set(text)
        lbl = getattr(self, 'status_label', None)
        if lbl is not None:
            colors = {
                'info': (GRAY_BG, '#334155', INPUT_BORDER),
                'ok': (GREEN_SOFT, GREEN_DARK, '#a7f3d0'),
                'warn': (WARN_BG, WARN_FG, WARN_BORDER),
                'err': (ERR_BG, ERR_FG, ERR_BORDER),
            }
            bg, fg, border = colors.get(kind, colors['info'])
            try:
                lbl.config(bg=bg, fg=fg, highlightbackground=border)
            except Exception:
                pass

    # ----- сеть в фоне -----
    def refresh_data_async(self):
        def worker():
            try:
                data, _sha = self.gh_client().get_data()
                self.events.put(('data', data))
            except Exception as e:
                self.events.put(('data_err', str(e)))
        threading.Thread(target=worker, daemon=True).start()

    def flush_pending(self):
        with self._pending_lock:
            items = load_pending()
            if not items or not self.cfg.get('token'):
                return 0
            client = self.gh_client()
            remaining = []
            sent = 0
            for it in items:
                try:
                    client.save_shift(it['point'], it['employeeId'], it['date'], it['start'], it['end'],
                                      'Смена %s: %s %s–%s (трей-программа ПВЗ)' % (
                                          POINT_INFO[it['point']]['short'], it['date'], it['start'], it['end']))
                    sent += 1
                except Exception:
                    remaining.append(it)
            save_pending(remaining)
            return sent

    def checker_loop(self):
        tick = 0
        while True:
            time.sleep(CHECK_INTERVAL)
            tick += 1
            try:
                now = datetime.now()
                with self._state_lock:
                    shown = self.state.get('lastShownDate', '')
                if should_auto_show(now, shown):
                    with self._state_lock:
                        self.state['lastShownDate'] = today_str(now)
                    self.save_state()
                    # утреннее открытие — всегда сначала выбор сотрудника
                    self.events.put(('show', 'emp'))
            except Exception:
                log_error('checker: %s' % sys.exc_info()[1])
            if tick % 4 == 0:
                try:
                    sent = self.flush_pending()
                    if sent:
                        self.events.put(('pending_sent', sent))
                except Exception:
                    log_error('flush: %s' % sys.exc_info()[1])

    def socket_loop(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind(('127.0.0.1', self.info['port']))
            srv.listen(5)
        except OSError:
            return
        while True:
            try:
                conn, _addr = srv.accept()
                try:
                    conn.recv(64)
                except OSError:
                    pass
                conn.close()
                self.events.put(('show', None))
            except OSError:
                return

    def signal_existing(self):
        try:
            s = socket.create_connection(('127.0.0.1', self.info['port']), timeout=1)
            s.sendall(b'SHOW')
            s.close()
            return True
        except OSError:
            return False

    # ----- трей -----
    def tray_loop(self):
        try:
            import pystray
            from pystray import Menu, MenuItem

            def current_name():
                emp = find_employee(self.data, self.state.get('employeeId', '')) if self.data else None
                return emp.get('name') if emp else 'не выбран'

            menu = Menu(
                MenuItem(lambda item: 'Сотрудник: %s' % current_name(), None, enabled=False),
                Menu.SEPARATOR,
                MenuItem('Открыть программу', lambda icon, item: self.events.put(('show', None)), default=True),
                MenuItem('Сменить сотрудника', lambda icon, item: self.events.put(('show', 'emp'))),
                Menu.SEPARATOR,
                MenuItem('Выход', lambda icon, item: self.events.put(('exit', None))),
            )
            icon = pystray.Icon('pvz_' + self.point, make_icon_image(self.point, 64),
                                'ПВЗ %s — учёт рабочего времени' % self.info['short'], menu)
            self.tray_icon = icon
            icon.run()
        except Exception:
            log_error('tray: %r' % (sys.exc_info()[1],))

    def tray_notify(self, message):
        try:
            if self.tray_icon is not None:
                self.tray_icon.notify(message, 'ПВЗ %s' % self.info['short'])
        except Exception:
            pass

    def open_instruction(self, mode='view'):
        """Показать инструкцию «как открыть программу из трея» внутри окна программы."""
        if mode != 'before_save':
            self._pending_save = None
        self._instr_mode = mode
        self._instr_return = self.current_screen if self.current_screen in ('emp', 'shift') else 'shift'
        self.show_frame('instruction')

    def enter_instruction(self):
        if self._instr_mode == 'before_save':
            self.instr_note.config(
                text='После сохранения окно само свернётся в трей — это нормально, программа продолжит работать.')
            self.instr_continue_btn.config(text='Продолжить')
            self.instr_back_btn.pack(fill='x', pady=(4, 0))
        else:
            self.instr_note.config(
                text='Окно программы сворачивается в трей после сохранения. Открыть обратно можно тремя шагами ниже.')
            self.instr_continue_btn.config(text='Закрыть')
            self.instr_back_btn.pack_forget()

    def on_instruction_continue(self):
        if self._instr_mode == 'before_save' and self._pending_save:
            ctx = self._pending_save
            self._pending_save = None
            self._instr_mode = 'view'
            self.show_frame('shift')
            if ctx['slot'] == 2:
                self.switch_slot(2)
            self._start_save(ctx)
        else:
            self.show_frame(self._instr_return or 'shift')

    def on_instruction_back(self):
        self._pending_save = None
        self._instr_mode = 'view'
        self.show_frame(self._instr_return or 'shift')

    def on_secret_key(self, event):
        """Скрытый вход в настройки с токеном: секретная буква 3 раза подряд."""
        if self.current_screen == 'settings':
            self._secret_count = 0
            self._secret_last = None
            return
        ch = event.char if getattr(event, 'char', None) else ''
        self._secret_count, self._secret_last, triggered = secret_step(
            self._secret_count, self._secret_last, time.monotonic(), ch)
        if triggered:
            self.show_frame('settings')

    # ----- окно -----
    def _draw_top_strip_event(self, event):
        if event.width and abs(event.width - getattr(self, '_strip_w', 0)) > 2:
            self._strip_w = event.width
            self._draw_top_strip(event.width)

    def _draw_top_strip(self, width):
        c = self.top_strip
        c.delete('all')
        stops = HERO_STOPS
        for x in range(max(1, width)):
            t = x / max(1, width - 1)
            if t < 0.5:
                a, b, u = stops[0], stops[1], t * 2
            else:
                a, b, u = stops[1], stops[2], (t - 0.5) * 2
            col = '#%02x%02x%02x' % tuple(round(a[i] + (b[i] - a[i]) * u) for i in range(3))
            c.create_line(x, 0, x, 8, fill=col, width=1)

    def build_ui(self):
        root = tk.Tk()
        self.root = root
        try:
            if _UI_SCALE != 1.0:
                root.tk.call('tk', 'scaling', 4.0 * _UI_SCALE / 3.0)
        except Exception:
            pass
        root.title('ПВЗ %s — рабочее время' % self.info['short'])
        root.resizable(True, True)
        try:
            _ico = find_icon_file(self.point)
            if _ico:
                root.iconbitmap(_ico)
        except Exception:
            pass
        root.protocol('WM_DELETE_WINDOW', self.hide_window)

        try:
            import tkinter.font as tkfont
            tkfont.nametofont('TkDefaultFont').configure(family='Segoe UI', size=11)
        except Exception:
            pass
        root.option_add('*background', CARD_BG)
        root.option_add('*foreground', INK)
        style = ttk.Style(root)
        style.configure('Site.Horizontal.TProgressbar', background=GREEN, troughcolor=GRAY_BG,
                        bordercolor=INPUT_BORDER, lightcolor=GREEN, darkcolor=GREEN_DARK)
        root.configure(bg=SITE_BG)
        main = tk.Frame(root, bg=SITE_BG, padx=14, pady=10)
        main.pack(fill='both', expand=True)
        self.top_strip = tk.Canvas(main, height=8, bg=GREEN_DEEP, highlightthickness=0, bd=0)
        self.top_strip.pack(fill='x', pady=(0, 10))
        self._strip_w = 0
        self.top_strip.bind('<Configure>', self._draw_top_strip_event)
        self.status_var = tk.StringVar(value='● Соединение с GitHub…')
        self.status_label = tk.Label(main, textvariable=self.status_var, wraplength=int(360*_UI_SCALE), justify='left',
                                     anchor='w', padx=10, pady=6, bg=GRAY_BG, fg='#334155',
                                     font=('Segoe UI', 10, 'bold'), highlightthickness=1,
                                     highlightbackground=INPUT_BORDER)
        self.status_label.pack(side='bottom', pady=(10, 0), fill='x')

        self.frames['emp'] = self.build_emp_frame(main)
        self.frames['shift'] = self.build_shift_frame(main)
        self.frames['settings'] = self.build_settings_frame(main)
        self.frames['instruction'] = self.build_instruction_frame(main)
        self.show_frame('emp')
        root.withdraw()
        root.bind_all('<KeyPress>', self.on_secret_key)
        root.after(150, self.pump_events)

    def center_window(self, w, h):
        root = self.root
        w = int(w * _UI_SCALE)
        h = int(h * _UI_SCALE)
        root.minsize(w, h)
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        root.geometry('%dx%d+%d+%d' % (w, h, x, y))

    def show_frame(self, name):
        self.current_screen = name
        sizes = {'emp': (400, 580), 'shift': (440, 760), 'settings': (480, 620), 'instruction': (440, 750)}
        for fname, fr in self.frames.items():
            if fname == name:
                fr.pack(fill='both', expand=True)
            else:
                fr.pack_forget()
        w, h = sizes.get(name, (420, 480))
        self.center_window(w, h)
        if name == 'shift':
            self.enter_shift_screen()
        elif name == 'emp':
            self.enter_emp_screen()
        elif name == 'instruction':
            self.enter_instruction()

    def hide_window(self):
        if self.root is not None:
            self.root.withdraw()

    def show_window(self, screen=None):
        if screen is None:
            # при любом открытии программы сначала всегда выбор сотрудника
            screen = 'emp'
        self.root.deiconify()
        self.root.lift()
        try:
            self.root.attributes('-topmost', True)
            self.root.after(400, lambda: self.root.attributes('-topmost', False))
        except Exception:
            pass
        self.show_frame(screen)
        self.root.focus_force()
        self.refresh_data_async()

    def _employee_list_has(self, emp_id):
        return self.data is not None and find_employee(self.data, emp_id) is not None

    def pump_events(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == 'show':
                    self.show_window(payload)
                elif kind == 'exit':
                    self.shutdown()
                    return
                elif kind == 'data':
                    self.on_data_loaded(payload)
                elif kind == 'data_err':
                    self.on_data_error(payload)
                elif kind == 'saved_ok':
                    self.on_saved_ok(payload)
                elif kind == 'saved_err':
                    self.on_saved_err(payload)
                elif kind == 'pending_sent':
                    self.set_status('✓ Отправлены смены, которые ждали сеть: %d шт.' % payload, 'ok')
                    self.tray_notify('Смены отправлены на GitHub: %d шт.' % payload)
                    self.refresh_data_async()
                elif kind == 'test_ok':
                    self.set_status('✓ Соединение с GitHub работает, данные читаются', 'ok')
                elif kind == 'test_err':
                    self.set_status('Не удалось подключиться к GitHub: %s' % payload, 'err')
        except queue.Empty:
            pass
        if self.root is not None:
            try:
                self.root.after(150, self.pump_events)
            except Exception:
                pass

    def shutdown(self):
        try:
            if self.tray_icon is not None:
                self.tray_icon.stop()
        except Exception:
            pass
        if self.root is not None:
            self.root.destroy()
            self.root = None

    # ----- экран выбора сотрудника -----
    def build_emp_frame(self, parent):
        fr = tk.Frame(parent, bg=CARD_BG, highlightbackground=CARD_BORDER, highlightthickness=1, padx=14, pady=10)
        tk.Label(fr, text='ПВЗ %s (%s)' % (self.info['short'], self.info['label']),
                  font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        tk.Label(fr, text='Сегодня: %s' % today_label(), foreground='#475569').pack(anchor='w', pady=(2, 10))
        tk.Label(fr, text='Кто работает на этом пункте? Выберите себя:').pack(anchor='w')

        self.emp_list = tk.Listbox(fr, height=6, font=('Segoe UI', 12), activestyle='none', exportselection=False, bg='#ffffff', fg=INK, relief='flat', bd=0, highlightthickness=2, highlightbackground=INPUT_BORDER, highlightcolor=GREEN, selectbackground=GREEN_SOFT, selectforeground=INK)
        self.emp_list.pack(fill='both', expand=True, pady=8)
        self.emp_list.bind('<Double-Button-1>', lambda e: self.emp_continue())
        self.emp_list.bind('<<ListboxSelect>>', lambda e: self.emp_enable_button())

        self.emp_hint = tk.Label(fr, text='', wraplength=int(340*_UI_SCALE), foreground='#b45309')
        self.emp_hint.pack(anchor='w', pady=(0, 6))

        self.emp_continue_btn = make_button(fr, 'Продолжить', self.emp_continue, 'primary', state='disabled')
        self.emp_continue_btn.pack(fill='x', pady=2)
        tk.Label(fr, text='После выбора откроется окно, где нужно указать время работы и нажать «Сохранить». '
                           'Окно само свернётся в трей — открыть его обратно можно значком у часов.',
                  wraplength=int(340*_UI_SCALE), foreground='#64748b').pack(anchor='w', pady=(6, 0))
        make_button(fr, 'Инструкция с картинками: открыть из трея', lambda: self.open_instruction('view'), 'outline', size=11).pack(fill='x', pady=(6, 0))
        row = tk.Frame(fr)
        row.pack(fill='x', pady=(10, 0))
        make_button(row, 'Обновить список', self.refresh_data_async, 'gray', size=11).pack(side='left')
        return fr

    def enter_emp_screen(self):
        self.update_emp_list()

    def update_emp_list(self):
        if not hasattr(self, 'emp_list'):
            return
        emps = point_employees(self.data, self.point) if self.data else []
        self.emp_list.delete(0, 'end')
        self.emp_ids = []
        for e in emps:
            self.emp_list.insert('end', e.get('name', ''))
            self.emp_ids.append(e.get('id', ''))
        remembered = self.state.get('employeeId', '')
        if remembered in self.emp_ids:
            idx = self.emp_ids.index(remembered)
            self.emp_list.selection_set(idx)
            self.emp_list.activate(idx)
            self.emp_enable_button()
        else:
            self.emp_enable_button()
        if self.data is None:
            self.emp_hint.config(text='Загружаю список сотрудников с GitHub…')
        elif not emps:
            self.emp_hint.config(text='На этом пункте пока нет сотрудников. Добавьте сотрудника на сайте, здесь он появится сам.')
        else:
            self.emp_hint.config(text='')

    def emp_enable_button(self):
        try:
            has = len(self.emp_list.curselection()) > 0
        except Exception:
            has = False
        try:
            self.emp_continue_btn.config(state='normal' if has else 'disabled')
        except Exception:
            pass

    def emp_continue(self):
        sel = self.emp_list.curselection()
        if not sel:
            return
        emp_id = self.emp_ids[sel[0]]
        self.current_employee_id = emp_id
        with self._state_lock:
            self.state['employeeId'] = emp_id
        self.save_state()
        # сразу окно времени: сотрудник указывает время и нажимает «Сохранить» —
        # после сохранения окно само свернётся в трей
        self.show_frame('shift')

    # ----- экран ввода времени -----
    def build_shift_frame(self, parent):
        fr = tk.Frame(parent, bg=CARD_BG, highlightbackground=CARD_BORDER, highlightthickness=1, padx=14, pady=10)
        head = tk.Frame(fr)
        head.pack(fill='x')
        # Название ограничено по ширине: длинное имя переносится на 2-ю строку слева,
        # а кнопка справа всегда помещается целиком (раньше её текст обрезался)
        self.shift_emp_label = tk.Label(head, text='', font=('Segoe UI', 17, 'bold'),
                                        wraplength=int(185 * _UI_SCALE), justify='left', anchor='w')
        self.shift_emp_label.pack(side='left')
        _badge = POINT_BADGE[self.point]
        tk.Label(head, text=self.info['short'], bg=_badge['bg'], fg=_badge['fg'],
                 font=('Segoe UI', 10, 'bold'), padx=8, pady=2).pack(side='left', padx=(8, 0))
        change_btn = make_button(head, 'Сменить сотрудника', lambda: self.show_frame('emp'), 'gray', size=11)
        change_btn.config(padx=int(10 * _UI_SCALE))
        change_btn.pack(side='right')

        # Переключатель смен вверху окна: 1-я смена / вторая смена (максимум две в день)
        switcher = tk.Frame(fr, bg=GRAY_BG, padx=4, pady=4)
        switcher.pack(fill='x', pady=(6, 0))
        self.slot1_btn = tk.Button(switcher, text='1-я смена', font=('Segoe UI', 11, 'bold'), pady=6, relief='flat', bd=0, cursor='hand2',
                                   command=lambda: self.switch_slot(1))
        self.slot2_btn = tk.Button(switcher, text='+ Вторая смена (необязательно)', font=('Segoe UI', 11, 'bold'), pady=6, relief='flat', bd=0, cursor='hand2',
                                   command=lambda: self.switch_slot(2))
        self.slot1_btn.pack(side='left', fill='y', padx=(0, 4))
        self.slot2_btn.pack(side='left', fill='x', expand=True, padx=(4, 0))

        tk.Label(fr, text='Дата: %s — берётся с этого компьютера автоматически' % today_label(),
                  foreground='#475569', wraplength=int(380*_UI_SCALE), justify='left').pack(anchor='w', pady=(4, 2))

        self.existing_label = tk.Label(fr, text='', wraplength=int(380*_UI_SCALE), foreground='#b45309', justify='left', anchor='w')
        self.existing_label.pack(anchor='w', pady=(2, 0))

        form = tk.Frame(fr)
        form.pack(anchor='w', pady=(4, 0))
        tk.Label(form, text='Начало работы').grid(row=0, column=0, sticky='w')
        tk.Label(form, text='Конец работы').grid(row=0, column=1, sticky='w', padx=(12, 0))
        self.start_var = tk.StringVar(value='09:00')
        self.end_var = tk.StringVar(value='21:00')
        big = ('Segoe UI', 20, 'bold')
        _entry_kw = dict(bg=INPUT_BG, fg=INK, relief='flat', bd=0, highlightthickness=2,
                         highlightbackground=INPUT_BORDER, highlightcolor=GREEN, insertbackground=INK)
        self.start_entry = tk.Entry(form, textvariable=self.start_var, width=7, font=big, justify='center', **_entry_kw)
        self.end_entry = tk.Entry(form, textvariable=self.end_var, width=7, font=big, justify='center', **_entry_kw)
        self.start_entry.grid(row=1, column=0, sticky='w', pady=(2, 0))
        self.end_entry.grid(row=1, column=1, sticky='w', padx=(12, 0), pady=(2, 0))
        tk.Label(form, text='Формат: часы и минуты, например 09:00. '
                             'Если конец раньше начала — смена считается через полночь.',
                  wraplength=int(380*_UI_SCALE), foreground='#64748b').grid(row=2, column=0, columnspan=2, sticky='w', pady=(4, 0))
        for entry, var in ((self.start_entry, self.start_var), (self.end_entry, self.end_var)):
            var.trace_add('write', lambda *a: self.on_time_edited())
            entry.bind('<KeyRelease>', lambda e: self._mark_typed())
            entry.bind('<FocusOut>', lambda e, v=var: self.normalize_time_var(v))

        self.preview_label = tk.Label(fr, text='', font=('Segoe UI', 13, 'bold'), fg=GREEN_DARK, wraplength=int(380*_UI_SCALE))
        self.preview_label.pack(anchor='w', pady=(4, 0))

        self.warning_label = tk.Label(fr, text='', wraplength=int(380*_UI_SCALE), justify='left', font=('Segoe UI', 11, 'bold'),
                                      padx=10, pady=8, anchor='w')
        self.warning_label.pack(fill='x', pady=(10, 0))

        self.hold_frame = tk.Frame(fr)
        self.hold_label = tk.Label(self.hold_frame, text='Удерживайте кнопку 10 секунд, чтобы подтвердить короткую смену',
                                    wraplength=int(380*_UI_SCALE))
        self.hold_label.pack(anchor='w', pady=(8, 2))
        self.hold_bar = ttk.Progressbar(self.hold_frame, maximum=100, value=0, length=int(420 * _UI_SCALE), style='Site.Horizontal.TProgressbar')
        self.hold_bar.pack(fill='x', pady=(0, 4))
        self.hold_button = tk.Button(self.hold_frame, text='Подтверждаю: работал(а) именно столько',
                                     font=('Segoe UI', 11, 'bold'), pady=8, relief='flat', bd=0, cursor='hand2',
                                     bg=WARN_BG, fg=WARN_FG, activebackground='#fef3c7', activeforeground=WARN_FG)
        self.hold_button.pack(fill='x')
        self.hold_button.bind('<ButtonPress-1>', self.on_hold_start)
        self.hold_button.bind('<ButtonRelease-1>', self.on_hold_end)
        self.hold_frame.pack(fill='x', pady=(2, 0))
        self.hold_frame.pack_forget()

        self.save_btn = make_button(fr, 'Сохранить смену', self.on_save_click, 'primary', size=13)
        self.save_btn.pack(fill='x', pady=(6, 2))

        # Подсказка внизу окна: окно само свернётся в трей, как открыть обратно
        hint = tk.Label(fr, text=('После «Сохранить» окно само свернётся в трей — это нормально. '
                                  'Чтобы открыть снова: нажмите стрелку ^ возле часов (справа внизу) и дважды кликните значок ПВЗ %s. '
                                  'Вторая смена добавляется там же — кнопкой вверху окна.'
                                  % self.info['short']),
                        wraplength=int(380*_UI_SCALE), justify='left', bg=WARN_BG, fg=WARN_FG, padx=10, pady=8, anchor='w', highlightthickness=1, highlightbackground=WARN_BORDER)
        hint.pack(fill='x', pady=(6, 0))
        make_button(fr, 'Инструкция с картинками: открыть из трея', lambda: self.open_instruction('view'), 'outline', size=11).pack(fill='x', pady=(6, 0))
        self.warning_label.pack_forget()
        return fr

    def normalize_time_var(self, var):
        mins = parse_hm(var.get())
        if mins is not None:
            var.set(fmt_hm(mins))

    def _reset_confirm(self):
        self._confirm_done = False
        self._hold_start_ts = None
        if self._hold_job:
            try:
                self.root.after_cancel(self._hold_job)
            except Exception:
                pass
            self._hold_job = None
        if hasattr(self, 'hold_bar'):
            self.hold_bar['value'] = 0
            self.hold_label.config(text='Удерживайте кнопку 10 секунд, чтобы подтвердить короткую смену')

    def _mark_typed(self):
        self.slot_typed[self.current_slot] = True
        self._user_typed_time = True

    def on_time_edited(self):
        self._reset_confirm()
        self.refresh_shift_state()

    def today_shifts(self):
        if not self.data or not self.current_employee_id:
            return []
        return day_shifts(self.data, self.current_employee_id, today_str(), self.point)

    def slot_shift(self, slot):
        lst = self.today_shifts()
        return lst[slot - 1] if len(lst) >= slot else None

    def switch_slot(self, slot):
        if self._busy or slot not in (1, 2) or slot == self.current_slot:
            return
        self.slot_values[self.current_slot] = (self.start_var.get(), self.end_var.get())
        self.current_slot = slot
        self.load_slot_values(slot)
        self.update_slot_switcher()
        self.refresh_shift_state()

    def update_slot_switcher(self):
        if not hasattr(self, 'slot1_btn'):
            return
        lst = self.today_shifts()
        has1, has2 = len(lst) >= 1, len(lst) >= 2
        active = {'bg': GREEN, 'fg': '#ffffff', 'activebackground': GREEN_DARK}
        idle = {'bg': GRAY_BG, 'fg': '#475569', 'activebackground': '#e2e8f0'}
        st1 = active if self.current_slot == 1 else idle
        self.slot1_btn.config(text='1-я смена' + (' ✓' if has1 else ''),
                              state='disabled' if self._busy else 'normal', **st1)
        if has2:
            txt2, state2 = '2-я смена ✓', 'normal'
        elif has1:
            txt2, state2 = '+ Вторая смена (необязательно)', 'disabled' if self._busy else 'normal'
        else:
            txt2, state2 = 'Вторая смена (необязательно)', 'disabled'
        st2 = active if self.current_slot == 2 else idle
        self.slot2_btn.config(text=txt2, state=state2, **st2)

    def load_slot_values(self, slot):
        sh = self.slot_shift(slot)
        if sh:
            self.start_var.set(sh.get('start', '09:00'))
            self.end_var.set(sh.get('end', '21:00'))
            self.existing_label.config(
                text='Это %d-я смена на сегодня: %s–%s. Можно поправить время и сохранить.' % (
                    slot, sh.get('start', ''), sh.get('end', '')), foreground='#b45309')
            return
        if self.slot_typed.get(slot):
            sv, ev = self.slot_values.get(slot, ('09:00', '21:00'))
            self.start_var.set(sv)
            self.end_var.set(ev)
        elif slot == 2:
            first = self.slot_shift(1)
            self.start_var.set((first or {}).get('end', '09:00'))
            self.end_var.set('21:00')
        else:
            self.start_var.set('09:00')
            self.end_var.set('21:00')
        if slot == 2:
            first = self.slot_shift(1)
            if first:
                self.existing_label.config(
                    text='Добавляете вторую смену. Первая сегодня: %s–%s.' % (first.get('start', ''), first.get('end', '')),
                    foreground='#64748b')
            else:
                self.existing_label.config(text='Сначала укажите и сохраните первую смену.', foreground='#64748b')
        else:
            self.existing_label.config(text='Сегодня смен ещё нет — укажите время первой смены.', foreground='#64748b')

    def enter_shift_screen(self):
        emp = find_employee(self.data, self.current_employee_id) if self.data else None
        name = emp.get('name', '') if emp else ''
        self.shift_emp_label.config(text='%s · ПВЗ %s' % (name or 'Сотрудник', self.info['short']))
        # окно всегда открывается с изменения первой смены
        self.current_slot = 1
        self.load_slot_values(1)
        self.update_slot_switcher()
        self.refresh_shift_state()

    def current_base_pay(self):
        sh = self.slot_shift(self.current_slot)
        if sh and sh.get('basePay'):
            try:
                return int(sh['basePay'])
            except (TypeError, ValueError):
                pass
        return point_base_pay(self.data, self.point)

    def refresh_shift_state(self):
        if not hasattr(self, 'preview_label'):
            return
        s_min = parse_hm(self.start_var.get())
        e_min = parse_hm(self.end_var.get())
        if s_min is None or e_min is None:
            self.preview_label.config(text='Укажите начало и конец работы в формате ЧЧ:ММ (например, 09:00 и 21:00).')
            self.warning_label.pack_forget()
            self.hold_frame.pack_forget()
            self._classify = 'ok'
            self.save_btn.config(state='disabled' if not self._busy else 'disabled')
            return
        minutes = shift_minutes(s_min, e_min)
        cls = classify_duration(minutes)
        self._classify = cls
        pay = pay_preview(self.current_base_pay(), minutes)
        self.preview_label.config(text='Длительность: %s · ≈ %s' % (fmt_duration(minutes), money(pay)))
        if cls == 'block':
            self.warning_label.config(
                bg=ERR_BG, fg=ERR_FG, highlightbackground=ERR_BORDER,
                text=('⛔ Слишком короткая смена: %s — меньше одного часа. '
                      'Продолжить нельзя. Похоже, время указано случайно — проверьте начало и конец работы.'
                      % fmt_duration(minutes)))
            self.warning_label.pack(fill='x', pady=(10, 0))
            self.hold_frame.pack_forget()
            self.save_btn.config(state='disabled')
        elif cls == 'suspicious':
            self.warning_label.config(
                bg=WARN_BG, fg=WARN_FG, highlightbackground=WARN_BORDER,
                text=('⚠️ Подозрительно мало времени: %s. Похоже на попытку обмануть программу. '
                      'Если вы действительно работали так мало — удерживайте кнопку подтверждения 10 секунд ниже.'
                      % fmt_duration(minutes)))
            self.warning_label.pack(fill='x', pady=(10, 0))
            self.hold_frame.pack(fill='x', pady=(2, 0))
            self.save_btn.config(state='normal' if self._confirm_done and not self._busy else 'disabled')
        else:
            self.warning_label.pack_forget()
            self.hold_frame.pack_forget()
            self.save_btn.config(state='disabled' if self._busy else 'normal')

    # ----- подтверждение удержанием 10 секунд -----
    def on_hold_start(self, event=None):
        if self._confirm_done or self._classify != 'suspicious':
            return
        self._hold_start_ts = time.monotonic()
        self._hold_tick()

    def _hold_tick(self):
        if self._hold_start_ts is None:
            return
        elapsed = time.monotonic() - self._hold_start_ts
        self.hold_bar['value'] = min(100, elapsed / CONFIRM_SECONDS * 100)
        if elapsed >= CONFIRM_SECONDS:
            self._confirm_done = True
            self._hold_start_ts = None
            self.hold_bar['value'] = 100
            self.hold_label.config(text='✓ Подтверждено: короткая смена будет сохранена как есть.')
            self.refresh_shift_state()
            return
        self.hold_label.config(text='Удерживайте… осталось %.1f с' % (CONFIRM_SECONDS - elapsed))
        self._hold_job = self.root.after(100, self._hold_tick)

    def on_hold_end(self, event=None):
        if self._hold_job:
            try:
                self.root.after_cancel(self._hold_job)
            except Exception:
                pass
            self._hold_job = None
        if not self._confirm_done:
            self._hold_start_ts = None
            self.hold_bar['value'] = 0
            self.hold_label.config(text='Удерживайте кнопку 10 секунд, чтобы подтвердить короткую смену')

    # ----- сохранение -----
    def on_save_click(self):
        s_min = parse_hm(self.start_var.get())
        e_min = parse_hm(self.end_var.get())
        if s_min is None or e_min is None or not self.current_employee_id:
            return
        minutes = shift_minutes(s_min, e_min)
        cls = classify_duration(minutes)
        if cls == 'block':
            self.refresh_shift_state()
            return
        if cls == 'suspicious' and not self._confirm_done:
            self.refresh_shift_state()
            return
        slot = self.current_slot
        if slot == 2 and self.slot_shift(1) is None:
            self.set_status('Сначала сохраните первую смену, потом можно добавить вторую (кнопка вверху окна).', 'warn')
            self.switch_slot(1)
            return
        start_hm, end_hm = fmt_hm(s_min), fmt_hm(e_min)
        date_str = today_str()
        emp_id = self.current_employee_id
        emp = find_employee(self.data, emp_id) if self.data else None
        name = emp.get('name', '') if emp else ''
        self.normalize_time_var(self.start_var)
        self.normalize_time_var(self.end_var)
        self.slot_values[slot] = (start_hm, end_hm)
        # перед сохранением каждый раз показываем инструкцию внутри программы;
        # кнопка «Продолжить» на ней активна сразу — листать и дочитывать не нужно
        self._pending_save = {'slot': slot, 'date_str': date_str, 'start_hm': start_hm,
                              'end_hm': end_hm, 'emp_id': emp_id, 'name': name}
        self.open_instruction('before_save')

    def _start_save(self, ctx):
        slot = ctx['slot']
        date_str = ctx['date_str']
        start_hm = ctx['start_hm']
        end_hm = ctx['end_hm']
        emp_id = ctx['emp_id']
        name = ctx['name']
        self._busy = True
        self.save_btn.config(state='disabled')
        self.update_slot_switcher()
        self.set_status('Отправляю смену на GitHub…', 'info')
        token = self.cfg.get('token')

        def worker():
            if not token:
                self.events.put(('saved_err', '__NOTOKEN__'))
                return
            message = 'Смена №%d (%s): %s %s %s–%s (трей-программа ПВЗ)' % (
                slot, self.info['short'], name, date_str, start_hm, end_hm)
            try:
                new_data = self.gh_client().save_shift(self.point, emp_id, date_str, start_hm, end_hm, message, slot=slot)
                self.events.put(('saved_ok', (new_data, emp_id, date_str, start_hm, end_hm, slot)))
            except Exception as e:
                self.events.put(('saved_err', (str(e), emp_id, date_str, start_hm, end_hm, slot)))

        threading.Thread(target=worker, daemon=True).start()

    def on_saved_ok(self, payload):
        new_data, emp_id, date_str, start_hm, end_hm, slot = payload
        self.data = new_data
        self._busy = False
        self.slot_typed[slot] = False
        self.slot_values[slot] = (start_hm, end_hm)
        if slot == 1 and not self.slot_typed.get(2):
            self.slot_values[2] = (end_hm, '21:00')
        try:
            save_json_file(CACHE_FILE, new_data)
        except Exception:
            pass
        with self._state_lock:
            self.state['employeeId'] = emp_id
        self.save_state()
        self.set_status('✓ Сохранено: сайт уже видит смену №%d: %s–%s' % (slot, start_hm, end_hm), 'ok')
        self.tray_notify('Смена №%d сохранена и отправлена на GitHub ✓' % slot)
        self.update_slot_switcher()
        self.root.after(1200, self.hide_window)

    def on_saved_err(self, payload):
        self._busy = False
        self.update_slot_switcher()
        self.refresh_shift_state()
        if payload == '__NOTOKEN__':
            self.set_status('● Не настроено соединение с GitHub', 'err')
            return
        _msg, emp_id, date_str, start_hm, end_hm, slot = payload
        with self._pending_lock:
            items = [it for it in load_pending()
                     if not (it.get('employeeId') == emp_id and it.get('date') == date_str
                             and it.get('point') == self.point and it.get('slot', 1) == slot)]
            items.append({'point': self.point, 'employeeId': emp_id, 'date': date_str,
                          'start': start_hm, 'end': end_hm, 'slot': slot})
            save_pending(items)
        self.set_status('● Нет связи с GitHub: смена сохранена на компьютере и отправится автоматически', 'warn')
        self.tray_notify('Смена сохранена на компьютере, отправится при появлении сети.')

    # ----- данные с GitHub -----
    def on_data_loaded(self, data):
        self.data = data
        self.set_status('● Соединение установлено ✓', 'ok')
        try:
            save_json_file(CACHE_FILE, data)
        except Exception:
            pass
        self.update_emp_list()
        if self.current_screen == 'shift':
            emp = find_employee(data, self.current_employee_id) if self.current_employee_id else None
            if emp:
                self.shift_emp_label.config(text='%s · ПВЗ %s' % (emp.get('name', ''), self.info['short']))
                self.update_slot_switcher()
                if not self.slot_typed.get(self.current_slot):
                    self.load_slot_values(self.current_slot)
                self.refresh_shift_state()

    def on_data_error(self, msg):
        if self.data is None:
            cached = load_json_file(CACHE_FILE, None)
            if cached:
                self.data = cached
                self.set_status('● Нет связи с GitHub — показан сохранённый список', 'warn')
            else:
                self.set_status('● Нет связи с GitHub', 'err')
        self.update_emp_list()
        if self.current_screen == 'shift':
            self.refresh_shift_state()

    # ----- экран инструкции внутри программы -----
    def build_instruction_frame(self, parent):
        fr = tk.Frame(parent, bg=CARD_BG, highlightbackground=CARD_BORDER, highlightthickness=1, padx=14, pady=10)
        tk.Label(fr, text='Как открыть программу обратно из трея', font=('Segoe UI', 17, 'bold'), wraplength=int(380*_UI_SCALE)).pack(anchor='w')
        self.instr_note = tk.Label(fr, text='', wraplength=int(380*_UI_SCALE), foreground='#475569')
        self.instr_note.pack(anchor='w', pady=(4, 8))

        def img_label(fname, target_w, parent_widget):
            lbl = tk.Label(parent_widget, text='')
            path = find_help_file(fname)
            if path:
                try:
                    photo = None
                    try:
                        from PIL import Image, ImageTk
                        im = Image.open(path)
                        if im.width > target_w:
                            resample = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS', Image.BICUBIC)
                            im = im.resize((target_w, max(1, round(im.height * target_w / im.width))), resample)
                        photo = ImageTk.PhotoImage(im)
                    except Exception:
                        photo = tk.PhotoImage(file=path)
                        w = photo.width()
                        factor = max(1, w // target_w + 1) if w > target_w else 1
                        if factor > 1:
                            photo = photo.subsample(factor, factor)
                    lbl.config(image=photo)
                    self._instr_images.append(photo)
                except Exception:
                    lbl.config(text='(картинка: ' + fname + ')', foreground='#64748b')
            else:
                lbl.config(text='(картинка: ' + fname + ')', foreground='#64748b')
            return lbl

        tk.Label(fr, text='1. Посмотрите в правый нижний угол экрана, у часов. Красным обведена стрелочка ^ («развернуть»):',
                  wraplength=int(380*_UI_SCALE)).pack(anchor='w', pady=(2, 0))
        img_label('taskbar.png', 360, fr).pack(anchor='w', pady=(2, 6))
        tk.Label(fr, text='2. Нажмите стрелочку ^ — откроется панелька со значками программ:',
                  wraplength=int(380*_UI_SCALE)).pack(anchor='w', pady=(2, 0))
        img_label('hidden-icons.png', 288, fr).pack(anchor='w', pady=(2, 6))
        tk.Label(fr, text='3. Дважды кликните наш значок: на WB — фиолетовый с буквой W, на Ozon — синий с кружком:',
                  wraplength=int(380*_UI_SCALE)).pack(anchor='w', pady=(2, 0))
        icons_row = tk.Frame(fr)
        icons_row.pack(anchor='w', pady=(2, 2))
        img_label('icon-wb.png', 84, icons_row).pack(side='left', padx=(0, 6))
        tk.Label(icons_row, text='WB').pack(side='left', padx=(0, 18))
        img_label('icon-ozon.png', 84, icons_row).pack(side='left', padx=(0, 6))
        tk.Label(icons_row, text='Ozon').pack(side='left')

        self.instr_continue_btn = make_button(fr, 'Продолжить', self.on_instruction_continue, 'primary')
        self.instr_continue_btn.pack(fill='x', pady=(8, 0))
        self.instr_back_btn = make_button(fr, 'Назад', self.on_instruction_back, 'outline', size=11)
        self.instr_back_btn.pack(fill='x', pady=(4, 0))
        return fr

    # ----- экран настроек -----
    def build_settings_frame(self, parent):
        fr = tk.Frame(parent, bg=CARD_BG, highlightbackground=CARD_BORDER, highlightthickness=1, padx=14, pady=10)
        tk.Label(fr, text='Настройки GitHub', font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        tk.Label(fr, text='Пункт этого компьютера: %s (%s)' % (self.info['short'], self.info['label']),
                  foreground='#475569').pack(anchor='w', pady=(2, 10))
        fields = [
            ('owner', 'Владелец репозитория', 62),
            ('repo', 'Репозиторий', 48),
            ('branch', 'Ветка', 20),
            ('token', 'Токен GitHub', 92),
        ]
        self.cfg_vars = {}
        for key, label, _hint in fields:
            tk.Label(fr, text=label).pack(anchor='w', pady=(6, 0))
            var = tk.StringVar(value=str(self.cfg.get(key, '')))
            self.cfg_vars[key] = var
            entry = tk.Entry(fr, textvariable=var, show='*' if key == 'token' else '', bg=INPUT_BG, fg=INK, relief='flat', bd=0, highlightthickness=2, highlightbackground=INPUT_BORDER, highlightcolor=GREEN, insertbackground=INK, font=('Segoe UI', 11))
            entry.pack(fill='x')
        tk.Label(fr, text='Токен нужен, чтобы программа сама записывала смены в data.json на GitHub. '
                           'Он хранится только на этом компьютере. Получить токен: на сайте нажмите '
                           '«Настройки» → «Подключить GitHub» и следуйте инструкции (тип — «Contents: чтение '
                           'и запись», только для репозитория salary-calculation).',
                  wraplength=int(420*_UI_SCALE), foreground='#64748b').pack(anchor='w', pady=(10, 0))
        row = tk.Frame(fr)
        row.pack(fill='x', pady=(14, 0))
        make_button(row, 'Проверить соединение', self.on_test_connection, 'outline', size=11).pack(side='left')
        make_button(row, 'Сохранить настройки', self.on_save_settings, 'primary', size=11).pack(side='right')
        make_button(fr, 'Назад', lambda: self.show_frame('shift' if self.current_employee_id else 'emp'), 'gray', size=11).pack(anchor='w', pady=(10, 0))
        return fr

    def on_save_settings(self):
        for key, var in self.cfg_vars.items():
            self.cfg[key] = var.get().strip()
        self.cfg['point'] = self.point
        try:
            save_json_file(CONFIG_FILE, self.cfg)
        except Exception as e:
            self.set_status('Не удалось сохранить настройки: %s' % e)
            return
        if not self.cfg.get('token'):
            self.set_status('Настройки сохранены, но токен пустой: смены не будут отправляться на GitHub, пока не укажете токен.', 'warn')
        else:
            self.set_status('Настройки GitHub сохранены ✓', 'ok')
        self.refresh_data_async()
        threading.Thread(target=lambda: self.flush_pending(), daemon=True).start()

    def on_test_connection(self):
        for key, var in self.cfg_vars.items():
            self.cfg[key] = var.get().strip()
        self.cfg['point'] = self.point

        def worker():
            try:
                data, _sha = self.gh_client().get_data()
                self.events.put(('data', data))
                self.events.put(('test_ok', None))
            except Exception as e:
                self.events.put(('test_err', str(e)))

        self.set_status('Проверяю соединение с GitHub…', 'info')
        threading.Thread(target=worker, daemon=True).start()

    # ----- запуск -----
    def run(self):
        if tk is None:
            log_error('tkinter недоступен в этой сборке Python')
            return 1
        if self.signal_existing():
            return 0
        threading.Thread(target=self.socket_loop, daemon=True).start()
        threading.Thread(target=self.checker_loop, daemon=True).start()
        threading.Thread(target=self.tray_loop, daemon=True).start()
        self.build_ui()
        cached = load_json_file(CACHE_FILE, None)
        if cached:
            self.data = cached
            self.update_emp_list()
        self.refresh_data_async()
        threading.Thread(target=lambda: (time.sleep(5), self.flush_pending()), daemon=True).start()

        now = datetime.now()
        with self._state_lock:
            shown = self.state.get('lastShownDate', '')
        if should_auto_show(now, shown):
            with self._state_lock:
                self.state['lastShownDate'] = today_str(now)
            self.save_state()
        # при запуске окно сразу показываем (не прячем в трей) — всегда с выбора сотрудника
        self.show_window('emp')
        self.root.mainloop()
        return 0


def resolve_point(argv, cfg):
    if POINT in POINT_INFO:
        return POINT
    for i, a in enumerate(argv):
        if a == '--point' and i + 1 < len(argv) and argv[i + 1] in POINT_INFO:
            return argv[i + 1]
        if a.startswith('--point='):
            v = a.split('=', 1)[1]
            if v in POINT_INFO:
                return v
    if cfg.get('point') in POINT_INFO:
        return cfg['point']
    return 'wb'


def main():
    os.makedirs(APP_DIR, exist_ok=True)
    cfg = load_json_file(CONFIG_FILE, DEFAULT_CONFIG)
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, v)
    point = resolve_point(sys.argv[1:], cfg)
    cfg['point'] = point
    try:
        return TrayApp(cfg, point).run()
    except Exception:
        log_error('main:\n%s' % __import__('traceback').format_exc())
        return 1


if __name__ == '__main__':
    sys.exit(main())
