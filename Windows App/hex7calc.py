"""7-Bit Hex Calculator - Windows desktop version (Tkinter).

Same behaviour as the phone (PWA) version:
  * every byte holds 00-7F, overflow carries left (value = sum of byte x 128^n)
  * Hex / Decimal / Checksum shown for the entry and for the result
  * history tape (click a result to reuse it), 3 presets, SysEx checksum tool
  * a trailing F7 in the checksum box is treated as the end marker
"""
import json
import os
import re
import sys
import tkinter as tk

VERSION = '1.0.1'
AUTHOR = 'nmkeraj'

# ----------------------------------------------------------------------------
# Calculator logic
# ----------------------------------------------------------------------------
SYM = {'+': '+', '-': '\u2212', '*': '\u00d7', '/': '\u00f7'}
HIST_MAX = 5
PRESET_COUNT = 3


def is_op(x):
    return isinstance(x, str) and x in SYM


def hx(n):
    return format(n, '02X')


def num(parts):
    s = 0
    for b in parts:
        if b != '':
            s = s * 128 + int(b, 16)
    return s


def val(x):
    return x['v'] if 'v' in x else num(x['b'])


def to_bytes(v):
    v = abs(v)
    out = []
    while v > 0:
        out.insert(0, v & 127)
        v >>= 7
    return out or [0]


def fmt_v(v):
    return ('-' if v < 0 else '') + ' '.join(hx(b) for b in to_bytes(v))


def fmt_t(x):
    if is_op(x):
        return SYM[x]
    if 'b' in x:
        return ' '.join(b.rjust(2, '0') for b in x['b'])
    return fmt_v(x['v'])


def chk_of(v):
    s = sum(to_bytes(v))
    return (128 - s % 128) % 128


def trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def eval_t(t):
    """t = [n, op, n, op, n ...]; * and / first, then + and - left to right."""
    a = [t[0]]
    o = []
    for i in range(1, len(t), 2):
        op, n = t[i], t[i + 1]
        if op in '*/':
            left = a.pop()
            if op == '/' and n == 0:
                raise ZeroDivisionError('Divide by zero')
            a.append(left * n if op == '*' else trunc_div(left, n))
        else:
            o.append(op)
            a.append(n)
    r = a[0]
    for i, op in enumerate(o):
        r = r + a[i + 1] if op == '+' else r - a[i + 1]
    return r


def chk_norm(text, pad=True):
    """Tidy the checksum entry: hex pairs split by single spaces; a lone digit
    followed by a space is padded (40 0 7F -> 40 00 7F). pad=False while
    deleting, so a 0 can be removed."""
    t = [x for g in text.split() for x in re.findall(r'x|[0-9a-f]{1,2}', g, re.I)]
    sp = bool(re.search(r'\s$', text))
    out = ' '.join(('0' + x if pad and len(x) == 1 and x.lower() != 'x' and (i < len(t) - 1 or sp)
                    else x).upper() for i, x in enumerate(t))
    return out + (' ' if sp and t else '')


def chk_run(text, skip, pad=True):
    """SysEx checksum tool.

    Returns (formatted_text_or_None, output_line, full_message).
    """
    raw = re.sub(r'\s+', '', text)
    # split on spaces first so a single-digit byte stays its own byte
    # (40 0 7F = 40 00 7F)
    t = [x for g in text.split() for x in re.findall(r'x|[0-9a-f]{1,2}', g, re.I)]
    if not t:
        return None, '', ''
    if re.search(r'[^0-9a-fx]', raw, re.I):
        return None, 'Invalid character (use 0-9, A-F, x)', ''
    norm = chk_norm(text, pad)
    if sum(1 for x in t if x.lower() == 'x') > 1:
        return norm, 'Use only one x', ''
    term = False
    if t[-1].lower() == 'f7':
        t.pop()
        term = True
    xi = next((i for i, x in enumerate(t) if x.lower() == 'x'), -1)
    auto = xi < 0
    if auto:
        t.append('x')
        xi = len(t) - 1
    sk = skip if t[0].upper() == 'F0' else 0
    if xi <= sk:
        # no data bytes yet (only the skipped header): no checksum.
        # An x typed too early gets a hint.
        if auto:
            return norm, '', ''
        return norm, 'Put x after the data bytes' + (' (the first %d are skipped)' % sk if sk else ''), ''
    s = sum(int(t[i], 16) for i in range(sk, xi))
    c = (128 - s % 128) % 128
    t[xi] = hx(c)
    hi = any(int(x, 16) > 127 for x in t[sk:xi])
    if term:
        t.append('F7')
    msg = ' '.join(x.upper() if len(x) != 1 else '0' + x.upper() for x in t)
    out = 'Sum: %X (%d) \u00b7 Checksum: %s  \u2192  %s' % (s, s, hx(c), msg)
    if hi:
        out += '  (byte above 7F in data)'
    return norm, out, msg


class Calc:
    def __init__(self):
        self.toks = []     # list of {'b': [...]} / {'v': int} / op strings
        self.cur = []      # bytes being typed
        self.acc = None    # last result
        self.err = ''
        self.fresh = False
        self.hist = []     # [{'t': [...], 'r': '123'}]
        self.last = None   # (op, value) repeated by pressing = again

    # -- editing ------------------------------------------------------------
    def digit(self, d):
        self.err = ''
        self.fresh = False
        if self.acc is not None and not self.cur and not self.toks:
            self.acc = None
        if not self.cur and self.toks and not is_op(self.toks[-1]):
            self.toks.pop()            # typing replaces a reused negative value
        if not self.cur:
            self.cur.append(d)
        elif len(self.cur) > 1 and len(self.cur[-1]) >= 2:
            self.cur.append(d)         # grouping: after a space, every 2 digits
                                       # start a new byte (12 3456 = 12 34 56)
        else:
            self.cur[-1] += d

    def space(self):
        if self.cur and self.cur[-1] != '' and len(self.cur[-1]) < 3:
            self.cur.append('')

    def oper(self, op):
        self.err = ''
        start = self.acc if self.acc is not None else 0
        self.fresh = False
        if self.cur:
            self.toks.append({'b': [x for x in self.cur if x]})
            self.toks.append(op)
            self.cur = []
        elif self.toks:
            if is_op(self.toks[-1]):
                self.toks[-1] = op
            else:
                self.toks.append(op)
        else:
            self.toks.append({'v': start})
            self.toks.append(op)

    def back(self):
        self.err = ''
        if self.fresh:
            self.fresh = False
            self.acc = None
            return
        if self.cur:
            if self.cur[-1] == '':
                self.cur.pop()
            else:
                self.cur[-1] = self.cur[-1][:-1]
                if self.cur[-1] == '':
                    self.cur.pop()
        elif self.toks:
            t = self.toks.pop()
            if not is_op(t):
                if 'b' in t:
                    self.cur = list(t['b'])
            elif self.toks:
                p = self.toks.pop()
                if 'b' in p:
                    self.cur = list(p['b'])
        else:
            self.acc = None

    def clear(self):
        self.toks = []
        self.cur = []
        self.acc = None
        self.err = ''
        self.fresh = False
        self.last = None

    def equals(self):
        self.err = ''
        t = list(self.toks)
        if self.cur:
            t.append({'b': [x for x in self.cur if x]})
        if t and is_op(t[-1]):
            t.pop()
        if not t:
            # = again right after a result: repeat the last operation
            # (02 + 01 = 03, = 04, = 05)
            if self.fresh and self.acc is not None and self.last:
                op, n = self.last
                t = [{'v': self.acc}, op, {'v': n}]
            else:
                return
        try:
            flat = [x if is_op(x) else val(x) for x in t]
            r = eval_t(flat)
        except ZeroDivisionError as e:
            self.err = str(e)
            return
        self.last = (flat[-2], flat[-1]) if len(flat) >= 3 else None
        self.hist.insert(0, {'t': t, 'r': str(r)})
        del self.hist[HIST_MAX:]
        self.toks = []
        self.cur = []
        self.acc = r
        self.fresh = True

    def use_result(self, s):
        v = int(s)
        self.err = ''
        self.fresh = False
        if self.toks and not is_op(self.toks[-1]):
            self.toks.pop()            # replace a value already reused here
        if self.toks:
            self.cur = []
            if v < 0:
                self.toks.append({'v': v})
            else:
                self.cur = [hx(b) for b in to_bytes(v)]
        else:
            self.toks = []
            self.cur = []
            self.acc = v

    # -- display ------------------------------------------------------------
    def expr_text(self):
        parts = [fmt_t(x) for x in self.toks]
        if self.cur:
            # finished bytes get their 0 (3 then space = 03),
            # the byte being typed is shown as typed (same as the phone version)
            last = len(self.cur) - 1
            parts.append(' '.join(b.rjust(2, '0') if i < last else b
                                  for i, b in enumerate(self.cur)))
        text = ' '.join(p for p in parts if p != '')
        return text or ('0' if self.acc is None else '')

    def partial(self):
        """True while the second digit of a byte after a space is awaited."""
        return len(self.cur) > 1 and len(self.cur[-1]) == 1

    def main_text(self):
        v = self.current_value()
        if self.cur and self.partial():
            # half-typed byte: finished bytes (keeping a leading 00) + the digit so far
            bs = [hx(b) for b in to_bytes(num(self.cur[:-1]))] + [self.cur[-1]]
        else:
            bs = [hx(b) for b in to_bytes(v)]
        return ('-' if v < 0 else '') + ' '.join(bs)

    def current_value(self):
        if self.cur:
            return num(self.cur)
        last = self.toks[-1] if self.toks else None
        if last is not None and not is_op(last):
            return val(last)
        if last is not None and len(self.toks) > 1:
            return val(self.toks[-2])
        return self.acc if self.acc is not None else 0

    def paste_text(self, s):
        """Paste into the entry, same rules as the phone version: hex bytes
        (F0 41 10, 0x7F, 7Fh, commas) and + - * / (also \u00d7 \u00f7 \u2212).
        Pasting works like typing: 7F01 = one hex number, 7F 01 = 7-bit bytes."""
        s = str(s or '')
        s = s.replace('\u00d7', '*').replace('\u00f7', '/')
        s = s.replace('\u2212', '-').replace('\u2013', '-')
        s = re.sub(r'([+*/-])', r' \1 ', s)
        w = [re.sub(r'^([0-9a-f]+)h$', r'\1', re.sub(r'^(0x|\$)', '', x, flags=re.I), flags=re.I)
             for x in re.split(r'[\s,;]+', s) if x]
        if not w:
            self.err = 'Clipboard is empty'
            return
        if any(not re.fullmatch(r'[0-9a-f]+|[+*/-]', x, re.I) for x in w):
            self.err = 'Can\u2019t paste: use hex bytes like F0 41 10'
            return

        def typed(ws):
            # same rules as the keypad (digit / space), without touching the state
            c = []
            for wi, x in enumerate(ws):
                if wi > 0 and c and c[-1] != '' and len(c[-1]) < 3:
                    c.append('')
                for d in x.upper():
                    if not c:
                        c.append(d)
                    elif len(c) > 1 and len(c[-1]) >= 2:
                        c.append(d)
                    else:
                        c[-1] += d
            return [b for b in c if b]

        # a single number, maybe negative (-01 00): use it as a value
        if all(not is_op(x) or (i == 0 and x == '-' and len(w) > 1) for i, x in enumerate(w)):
            if w[0] == '-':
                self.use_result(str(-num(typed([x for x in w if not is_op(x)]))))
                return
        self.err = ''
        if not is_op(w[0]):
            self.cur = []                  # a pasted number replaces the one being typed
        prev = False
        for x in w:
            if is_op(x):
                self.oper(x)
                prev = False
                continue
            if prev:
                self.space()
            for d in x.upper():
                self.digit(d)
            prev = True

    def press(self, c):
        """c is one of 0-9 A-F, ' ', + - * /, '=', 'BS', 'CLR'."""
        if len(c) == 1 and c in '0123456789ABCDEF':
            self.digit(c)
        elif c == ' ':
            self.space()
        elif c in SYM:
            self.oper(c)
        elif c == '=':
            self.equals()
        elif c == 'BS':
            self.back()
        elif c == 'CLR':
            self.clear()


# ----------------------------------------------------------------------------
# Settings (history, presets, layout side)
# ----------------------------------------------------------------------------
def settings_path():
    base = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'Hex7Calc', 'settings.json')


def load_settings():
    data = {'hist': [], 'presets': [], 'calc_left': False, 'panel_open': False}
    try:
        with open(settings_path(), 'r', encoding='utf-8') as f:
            raw = json.load(f)
    except Exception:
        raw = {}
    try:
        for h in raw.get('hist', [])[:HIST_MAX]:
            int(h['r'])
            data['hist'].append({'t': h['t'], 'r': str(h['r'])})
    except Exception:
        data['hist'] = []
    try:
        for p in raw.get('presets', [])[:PRESET_COUNT]:
            data['presets'].append({'n': str(p.get('n', ''))[:20],
                                    'v': str(p.get('v', ''))})
    except Exception:
        data['presets'] = []
    while len(data['presets']) < PRESET_COUNT:
        data['presets'].append({'n': '', 'v': ''})
    data['calc_left'] = bool(raw.get('calc_left', False))
    data['panel_open'] = bool(raw.get('panel_open', False))   # side panel hidden by default
    return data


def save_settings(data):
    try:
        path = settings_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f)
    except Exception:
        pass


# ----------------------------------------------------------------------------
# Theme (follows Windows light / dark app setting)
# ----------------------------------------------------------------------------
# al/alh = A-F keys (darker than the number keys)
# sp/sph/spink = Space key (amber, so it stands apart)
LIGHT = dict(bg='#f4f5f7', card='#ffffff', ink='#14171c', mute='#6b7280',
             key='#e8eaee', keyh='#dde0e6', acc='#2563eb', acch='#1d4fd0',
             accink='#ffffff', op='#dbe6ff', oph='#c9d9ff', bad='#dc2626',
             line='#d6d9df', field='#f4f5f7',
             al='#c4c9d2', alh='#b7bdc8',
             sp='#fde4b8', sph='#fbd690', spink='#8a4b08')
DARK = dict(bg='#0f1115', card='#181b21', ink='#eceff4', mute='#8b93a1',
            key='#30353f', keyh='#3a404b', acc='#4c8dff', acch='#6aa0ff',
            accink='#0b1020', op='#27324d', oph='#31406a', bad='#ff6b6b',
            line='#2c313b', field='#0f1115',
            al='#1f232a', alh='#272c34',
            sp='#4a3612', sph='#5a4217', spink='#fbbf24')


def windows_dark():
    try:
        import winreg
        k = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize')
        return winreg.QueryValueEx(k, 'AppsUseLightTheme')[0] == 0
    except Exception:
        return False


def resource_path(name):
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


MONO = 'Consolas'
SANS = 'Segoe UI'


# ----------------------------------------------------------------------------
# GUI
# ----------------------------------------------------------------------------
class Fold(tk.Frame):
    """Simple collapsible section."""

    def __init__(self, master, title, pal, opened=False):
        super().__init__(master, bg=pal['card'])
        self.pal = pal
        self.title = title
        self.opened = opened
        self.head = tk.Label(self, anchor='w', bg=pal['card'], fg=pal['mute'],
                             font=(SANS, 10), cursor='hand2')
        self.head.pack(fill='x')
        self.head.bind('<Button-1>', lambda e: self.toggle())
        self.body = tk.Frame(self, bg=pal['card'])
        self._sync()

    def _sync(self):
        self.head.config(text=('\u25bc ' if self.opened else '\u25b6 ') + self.title)
        if self.opened:
            self.body.pack(fill='x', pady=(4, 0))
        else:
            self.body.pack_forget()

    def toggle(self):
        self.opened = not self.opened
        self._sync()


class App:
    def __init__(self, root):
        self.root = root
        self.pal = DARK if windows_dark() else LIGHT
        self.calc = Calc()
        self.settings = load_settings()
        self.calc.hist = self.settings['hist']
        self.chk_msg = ''
        self._lock = False

        p = self.pal
        root.title('7-Bit Hex Calculator v' + VERSION)
        root.configure(bg=p['bg'])
        try:
            root.iconbitmap(resource_path('icon.ico'))
        except Exception:
            pass

        self.outer = tk.Frame(root, bg=p['bg'])
        self.outer.pack(fill='both', expand=True, padx=16, pady=16)
        self.outer.rowconfigure(0, weight=1)

        self.keybtns = []
        self.calc_card = self.card()
        self.hist_card = self.card()
        self.build_calc(self.calc_card)
        self.build_hist(self.hist_card)
        # small chevron sitting on the calculator card's border, half-way down,
        # on the side panel's side: shows / hides the side panel
        self.edge = self.button(root, '', self.toggle_panel, 'mini',
                                font=(SANS, 11, 'bold'), width=1, padx=1, pady=4)
        self.edge.config(highlightthickness=1, highlightbackground=self.pal['line'])
        self.layout()

        root.bind('<Key>', self.on_key)
        root.bind('<Control-v>', self.on_paste_key)
        root.bind('<Button-1>', self.on_click, add='+')
        root.bind('<Control-V>', self.on_paste_key)
        self.render()
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), 480)
        self.centre()

    def work_area(self):
        """Screen area above the taskbar: (x, y, width, height)."""
        root = self.root
        sx, sy = 0, 0
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
                sx, sy, sw, sh = r.left, r.top, r.right - r.left, r.bottom - r.top
        except Exception:
            pass
        return sx, sy, sw, sh

    def need_height(self):
        """Window height needed to show both cards, even while the panel is hidden."""
        return max(self.calc_card.winfo_reqheight(), self.hist_card.winfo_reqheight()) + 32

    def centre(self):
        """Open the window in the middle of the screen (above the taskbar)."""
        root = self.root
        root.update_idletasks()
        sx, sy, sw, sh = self.work_area()
        avail = sh - 40                            # leave room for the title bar
        if self.need_height() > avail:
            # small screen (e.g. 1366x768 laptop): drop the hint line and use
            # flatter keys so nothing is cut off at the bottom
            self.hint.pack_forget()
            for b in self.keybtns:
                b.grid_configure(ipady=2, pady=3)
            root.update_idletasks()
            root.minsize(root.winfo_reqwidth(), 480)   # the hint no longer sets the width
        w = min(max(root.winfo_reqwidth(), root.minsize()[0]), sw)
        h = min(root.winfo_reqheight(), avail)
        x = sx + max(0, (sw - w) // 2)
        y = sy + max(0, (sh - h - 40) // 2)
        root.geometry('%dx%d+%d+%d' % (w, h, x, y))

    # -- helpers ------------------------------------------------------------
    def card(self):
        p = self.pal
        return tk.Frame(self.outer, bg=p['card'], highlightthickness=1,
                        highlightbackground=p['line'], highlightcolor=p['line'], padx=18, pady=16)

    def button(self, parent, text, cmd, kind='key', font=None, **kw):
        p = self.pal
        bg, hov, fg = {
            'key': (p['key'], p['keyh'], p['ink']),
            'alpha': (p['al'], p['alh'], p['ink']),
            'space': (p['sp'], p['sph'], p['spink']),
            'op': (p['op'], p['oph'], p['acc']),
            'eq': (p['acc'], p['acch'], p['accink']),
            'mini': (p['key'], p['keyh'], p['ink']),
        }[kind]
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                      activebackground=hov, activeforeground=fg,
                      disabledforeground=p['mute'], relief='flat', bd=0,
                      font=font or (SANS, 10), cursor='hand2', takefocus=0,
                      highlightthickness=0, **kw)
        b.bind('<Enter>', lambda e: b.config(bg=hov) if str(b['state']) != 'disabled' else None)
        b.bind('<Leave>', lambda e: b.config(bg=bg))
        return b

    @staticmethod
    def bs_range(s, a):
        """Backspace never costs a press on a space between bytes: it skips
        the space and deletes the digit before it; emptying the last byte also
        drops the space before it (0A 0A clears in 4 presses). Same as the phone."""
        if a < 1:
            return None
        if s[a - 1] == ' ':
            return (a - 2, a - 1) if a >= 2 and s[a - 2] != ' ' and s[a:].strip() else None
        return (a - 2, a) if a == len(s) and a >= 2 and s[a - 2] == ' ' else None

    def smart_back(self, e):
        w = e.widget
        if w.selection_present():
            return None
        r = self.bs_range(w.get(), w.index('insert'))
        if not r:
            return None
        w.icursor(r[0])
        w.delete(r[0], r[1])
        return 'break'

    def entry(self, parent, var, width=10, font=None):
        p = self.pal
        return tk.Entry(parent, textvariable=var, width=width, bg=p['field'],
                        fg=p['ink'], insertbackground=p['ink'], relief='flat',
                        font=font or (MONO, 11), highlightthickness=1,
                        highlightbackground=p['line'], highlightcolor=p['acc'])

    def layout(self):
        for w in (self.calc_card, self.hist_card):
            w.grid_forget()
        calc_left = self.settings['calc_left']      # True: side panel on the right
        opened = self.settings['panel_open']
        order = [self.calc_card, self.hist_card] if calc_left else [self.hist_card, self.calc_card]
        if not opened:
            order.remove(self.hist_card)
        weight = {self.calc_card: 3, self.hist_card: 2}
        for col in range(2):
            self.outer.columnconfigure(col, weight=0, uniform='')
        for col, w in enumerate(order):
            self.outer.columnconfigure(col, weight=weight[w])
            gap = (0, 8) if col == 0 and len(order) == 2 else (8, 0) if col == 1 else 0
            w.grid(row=0, column=col, sticky='nsew', padx=gap)
        # the chevron sits on the card's border, half inside and half outside
        self.edge.place(in_=self.calc_card, relx=1.0 if calc_left else 0.0,
                        rely=0.5, anchor='center', bordermode='outside')
        self.edge.lift()
        # arrow points the way the panel will move: out when hidden, back when shown
        out = '\u203a' if calc_left else '\u2039'      # \u203a / \u2039 chevrons
        back = '\u2039' if calc_left else '\u203a'
        self.edge.config(text=back if opened else out)

    def toggle_panel(self):
        """Show or hide the side panel."""
        self.settings['panel_open'] = not self.settings['panel_open']
        self.persist()
        self.relayout()

    def relayout(self):
        """Lay the cards out again after the side panel was shown, hidden or moved:
        the window grows or shrinks by the panel's width and moves so that the
        calculator stays where it is on the screen."""
        root = self.root
        root.update()
        m = re.match(r'(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)', root.geometry())
        oldw, h, x, y = (int(g) for g in m.groups())
        old_req = root.winfo_reqwidth()
        calc_x = self.calc_card.winfo_rootx()
        self.layout()
        root.update_idletasks()
        req = root.winfo_reqwidth()
        root.minsize(req, 480)
        sx, sy, sw, sh = self.work_area()
        w = min(max(req, oldw + req - old_req), sw)
        h = max(h, min(root.winfo_reqheight(), sh - 40))
        root.geometry('%dx%d+%d+%d' % (w, h, x, y))
        root.update()
        x += calc_x - self.calc_card.winfo_rootx()  # move back to where it was
        x = max(sx, min(x, sx + sw - w))            # but keep the window on the screen
        root.geometry('%dx%d+%d+%d' % (w, h, x, y))

    # -- calculator card ----------------------------------------------------
    def build_calc(self, c):
        p = self.pal
        tk.Label(c, text='7-BIT HEX CALCULATOR', bg=p['card'], fg=p['mute'],
                 font=(SANS, 10, 'bold'), anchor='w').pack(fill='x')
        erow = tk.Frame(c, bg=p['card'])
        erow.pack(fill='x', pady=(14, 0))
        self.paste_btn = self.button(erow, 'Paste', self.paste, 'mini', padx=10, pady=3)
        self.paste_btn.pack(side='left')
        self.expr = tk.Label(erow, text='', bg=p['card'], fg=p['mute'],
                             font=(MONO, 16), anchor='e', justify='right')
        self.expr.pack(side='right', fill='x', expand=True)

        row = tk.Frame(c, bg=p['card'])
        row.pack(fill='x', pady=(4, 0))
        self.copy_btn = self.button(row, 'Copy', self.copy_main, 'mini', padx=10, pady=3)
        self.copy_btn.pack(side='left', anchor='s')
        self.main = tk.Label(row, text='00', bg=p['card'], fg=p['ink'],
                             font=(MONO, 38, 'bold'), anchor='e')
        self.main.pack(side='right', fill='x', expand=True)

        self.hexl = tk.Label(c, bg=p['card'], fg=p['mute'], font=(MONO, 10), anchor='e')
        self.decl = tk.Label(c, bg=p['card'], fg=p['mute'], font=(MONO, 10), anchor='e')
        self.chkl = tk.Label(c, bg=p['card'], fg=p['mute'], font=(MONO, 10), anchor='e')
        for w in (self.hexl, self.decl, self.chkl):
            w.pack(fill='x')
        self.stl = tk.Label(c, bg=p['card'], fg=p['bad'], font=(SANS, 10), anchor='e')
        self.stl.pack(fill='x')

        pad = tk.Frame(c, bg=p['card'])
        pad.pack(fill='x', pady=(10, 0))
        for col in range(4):
            pad.columnconfigure(col, weight=1, uniform='k')
        kf = (SANS, 14, 'bold')
        rows = [
            [('D', 'D', 'alpha', 1), ('E', 'E', 'alpha', 1), ('F', 'F', 'alpha', 1), ('CLR', 'CLR', 'key', 1)],
            [('A', 'A', 'alpha', 1), ('B', 'B', 'alpha', 1), ('C', 'C', 'alpha', 1), ('\u232b', 'BS', 'key', 1)],
            [('7', '7', 'key', 1), ('8', '8', 'key', 1), ('9', '9', 'key', 1), ('\u00f7', '/', 'op', 1)],
            [('4', '4', 'key', 1), ('5', '5', 'key', 1), ('6', '6', 'key', 1), ('\u00d7', '*', 'op', 1)],
            [('1', '1', 'key', 1), ('2', '2', 'key', 1), ('3', '3', 'key', 1), ('\u2212', '-', 'op', 1)],
            [('0', '0', 'key', 1), ('SPACE', ' ', 'space', 2), ('+', '+', 'op', 1)],
            [('=', '=', 'eq', 4)],
        ]
        for r, items in enumerate(rows):
            col = 0
            for label, code, kind, span in items:
                b = self.button(pad, label, lambda k=code: self.press(k), kind,
                                font=('Segoe UI Symbol', 14, 'bold') if code == 'BS' else kf)
                b.grid(row=r, column=col, columnspan=span, sticky='nsew',
                       padx=4, pady=4, ipady=8)
                self.keybtns.append(b)
                col += span

        self.hint = tk.Label(c, bg=p['card'], fg=p['mute'], font=(SANS, 9), anchor='w',
                 justify='left', wraplength=420,
                 text='Each byte holds 00\u20137F; overflow carries left '
                      '(value = \u03a3 byte \u00d7 128\u207f). Keyboard: 0\u20139, A\u2013F, '
                      'Space, + \u2212 * /, Enter, Backspace, Esc, Ctrl+V to paste.')
        self.hint.pack(fill='x', pady=(10, 0))

    def build_checksum(self, c):
        p = self.pal
        f = Fold(c, 'Checksum (SysEx)', p, opened=True)
        f.pack(fill='x', pady=(12, 0))
        b = f.body
        self.cvar = tk.StringVar()
        self._chk_last = ''
        self.cin = self.entry(b, self.cvar, font=(MONO, 12))
        self.cin.pack(fill='x', ipady=4)
        self.cin.bind('<BackSpace>', self.smart_back)
        self.cvar.trace_add('write', lambda *a: self.chk_update(True))

        r = tk.Frame(b, bg=p['card'])
        r.pack(fill='x', pady=(8, 0))
        tk.Label(r, text='Skip first', bg=p['card'], fg=p['mute'], font=(MONO, 10)).pack(side='left')
        self.svar = tk.StringVar(value='5')
        self.csk = tk.Spinbox(r, from_=0, to=30, width=4, textvariable=self.svar,
                              bg=p['field'], fg=p['ink'], insertbackground=p['ink'],
                              relief='flat', font=(MONO, 11), highlightthickness=1,
                              highlightbackground=p['line'], highlightcolor=p['acc'],
                              buttonbackground=p['key'], command=lambda: self.chk_update(False))
        self.csk.pack(side='left', padx=8)
        self.svar.trace_add('write', lambda *a: self.chk_update(False))
        tk.Label(r, text='bytes', bg=p['card'], fg=p['mute'], font=(MONO, 10)).pack(side='left')
        note = tk.Label(b, text='when the entry starts with F0 (otherwise all bytes are summed)',
                        bg=p['card'], fg=p['mute'], font=(SANS, 9), anchor='w',
                        justify='left', wraplength=320)
        note.pack(fill='x', pady=(2, 0))

        self.cout = tk.Label(b, bg=p['card'], fg=p['ink'], font=(MONO, 10), anchor='w',
                             justify='left', wraplength=320)
        self.cout.pack(fill='x', pady=(8, 0))
        # wrap the text to the side panel's width
        for w in (note, self.cout):
            w.bind('<Configure>', lambda e, w=w: w.config(wraplength=max(200, e.width - 4)))
        r2 = tk.Frame(b, bg=p['card'])
        r2.pack(fill='x', pady=(6, 0))
        self.button(r2, 'Clear checksum', self.chk_clear, 'mini', padx=10, pady=3).pack(side='left')
        self.cfull = self.button(r2, 'Copy full', self.copy_full, 'mini', padx=10, pady=3)
        self.cfull.pack(side='left', padx=(8, 0))

    def build_presets(self, c):
        p = self.pal
        f = Fold(c, 'Presets', p, opened=True)
        f.pack(fill='x', pady=(10, 0))
        self.pre = []
        for i in range(PRESET_COUNT):
            self.build_preset_row(f.body, i)

    def build_about(self, c):
        p = self.pal
        f = Fold(c, 'About', p, opened=False)
        f.pack(side='bottom', fill='x', pady=(10, 0))   # always at the bottom
        tk.Label(f.body, bg=p['card'], fg=p['mute'], font=(MONO, 10), anchor='w',
                 justify='left',
                 text='7-Bit Hex Calculator\nVersion: v%s\nAuthor: %s' % (VERSION, AUTHOR)
                 ).pack(fill='x')

    def build_preset_row(self, parent, i):
        p = self.pal
        data = self.settings['presets'][i]
        row = tk.Frame(parent, bg=p['card'])
        row.pack(fill='x', pady=3)
        nvar = tk.StringVar(value=data['n'])
        vvar = tk.StringVar()
        if data['v'] != '':
            try:
                vvar.set(fmt_v(int(data['v'])))
            except Exception:
                data['v'] = ''
        ne = self.entry(row, nvar, width=12, font=(SANS, 10))
        ne.pack(side='left', ipady=3)
        ve = self.entry(row, vvar, width=14, font=(MONO, 11))
        ve.pack(side='left', padx=6, ipady=3, fill='x', expand=True)
        ve.bind('<BackSpace>', self.smart_back)
        use = self.button(row, 'Use', lambda: self.preset_use(i), 'mini', padx=8, pady=2)
        use.pack(side='left')
        sav = self.button(row, 'Save', lambda: self.preset_save(i), 'mini', padx=8, pady=2)
        sav.pack(side='left', padx=(6, 0))
        clr = self.button(row, '\u00d7', lambda: self.preset_clear(i), 'mini', padx=8, pady=2)
        clr.pack(side='left', padx=(6, 0))
        rec = dict(n=nvar, v=vvar, ve=ve, use=use)
        self.pre.append(rec)

        def on_name(*a):
            if len(nvar.get()) > 20:
                nvar.set(nvar.get()[:20])
            self.settings['presets'][i]['n'] = nvar.get()
            self.persist()

        def on_val(*a):
            if self._lock:
                return
            self.preset_check(i)

        nvar.trace_add('write', on_name)
        vvar.trace_add('write', on_val)
        self.preset_check(i, save=False)

    @staticmethod
    def preset_clean(x, pad=True):
        """Keep only hex digits and single spaces; group 12 3456 as 12 34 56.
        pad=False while deleting, so a 0 can be removed."""
        neg = '-' if re.match(r'\s*-', x) else ''
        x = re.sub(r'[^0-9a-fA-F ]', '', x).upper().lstrip(' ')
        x = re.sub(r' {2,}', ' ', x)
        g = x.split(' ')
        if len(g) >= 2:
            if len(g[0]) > 2:
                x = ''.join(g)
            else:
                x = ' '.join(t if i == 0 or len(t) <= 2 else
                             ' '.join(t[j:j + 2] for j in range(0, len(t), 2))
                             for i, t in enumerate(g))
                # a lone digit followed by a space gets its 0 (A A = 0A A),
                # like the checksum line
                r = x.split(' ')
                x = ' '.join('0' + t if pad and len(t) == 1 and i < len(r) - 1 else t
                             for i, t in enumerate(r))
        return neg + x

    def preset_check(self, i, save=True):
        p = self.pal
        rec = self.pre[i]
        raw = rec['v'].get()
        # no padding while deleting (A A -> 0A A, but 0| A stays 0 A)
        pad = len(raw) >= len(rec.get('last', ''))
        f = self.preset_clean(raw, pad)
        if f != raw:
            ve = rec['ve']
            pos = self.preset_clean(raw[:ve.index('insert')], pad)
            self._lock = True
            rec['v'].set(f)
            self._lock = False
            # Tk moves the cursor after the trace returns: place it once Tk is done
            self.root.after_idle(lambda: ve.icursor(len(pos)))
        t = f.replace('-', '').split()
        ok = True
        if not t:
            self.settings['presets'][i]['v'] = ''
            ok = False
            rec['ve'].config(highlightbackground=p['line'])
        else:
            v = num(t)
            self.settings['presets'][i]['v'] = str(-v if f.startswith('-') else v)
            rec['ve'].config(highlightbackground=p['line'])
        rec['use'].config(state='normal' if ok else 'disabled')
        rec['last'] = rec['v'].get()
        if save:
            self.persist()

    def preset_use(self, i):
        v = self.settings['presets'][i]['v']
        if v != '':
            self.calc.use_result(v)
            self.render()

    def preset_save(self, i):
        v = self.calc.current_value()
        self._lock = True
        self.pre[i]['v'].set(fmt_v(v))
        self._lock = False
        self.settings['presets'][i]['v'] = str(v)
        self.preset_check(i)

    def preset_clear(self, i):
        self.pre[i]['n'].set('')
        self.pre[i]['v'].set('')

    # -- side panel: Checksum, Presets, History, About ------------------------
    def build_hist(self, c):
        p = self.pal
        top = tk.Frame(c, bg=p['card'])
        top.pack(fill='x')
        self.swap_btn = self.button(top, '\u21c4 Swap sides', self.swap, 'mini', padx=10, pady=3)
        self.swap_btn.pack(side='left')

        self.build_checksum(c)
        self.build_presets(c)

        h = Fold(c, 'History tape', p, opened=True)
        h.pack(fill='x', pady=(10, 0))
        r = tk.Frame(h.body, bg=p['card'])
        r.pack(fill='x')
        tk.Label(r, text='Click a result to use it', bg=p['card'], fg=p['mute'],
                 font=(SANS, 10)).pack(side='left')
        self.button(r, 'Clear', self.hist_clear, 'mini', padx=12, pady=3).pack(side='right')
        self.hist_box = tk.Frame(h.body, bg=p['card'])
        self.hist_box.pack(fill='x', pady=(8, 0))

        self.build_about(c)

    def render_hist(self):
        p = self.pal
        for w in self.hist_box.winfo_children():
            w.destroy()
        if not self.calc.hist:
            tk.Label(self.hist_box, text='No calculations yet', bg=p['card'],
                     fg=p['mute'], font=(SANS, 10), anchor='w').pack(fill='x', pady=4)
            return
        for h in self.calc.hist:
            text = fmt_v(int(h['r']))
            lab = tk.Label(self.hist_box, text=text, bg=p['key'], fg=p['ink'],
                           font=(MONO, 12), anchor='e', padx=10, pady=6, cursor='hand2')
            lab.pack(fill='x', pady=3)
            lab.bind('<Button-1>', lambda e, r=h['r']: self.use_hist(r))
            lab.bind('<Enter>', lambda e, w=lab: w.config(bg=p['keyh']))
            lab.bind('<Leave>', lambda e, w=lab: w.config(bg=p['key']))

    def use_hist(self, r):
        self.calc.use_result(r)
        self.render()

    def hist_clear(self):
        self.calc.hist.clear()
        self.persist()
        self.render_hist()

    def swap(self):
        """Move the side panel to the other side; the calculator stays put."""
        self.settings['calc_left'] = not self.settings['calc_left']
        self.persist()
        self.relayout()

    # -- actions ------------------------------------------------------------
    def persist(self):
        self.settings['hist'] = self.calc.hist
        save_settings(self.settings)

    def press(self, c):
        self.calc.press(c)
        self.render()

    def on_key(self, e):
        w = e.widget
        if w.winfo_class() in ('Entry', 'Spinbox'):
            return
        ks, ch = e.keysym, e.char
        if ks in ('Return', 'KP_Enter'):
            self.press('=')
        elif ks == 'BackSpace':
            self.press('BS')
        elif ks in ('Escape', 'Delete'):
            self.press('CLR')
        elif ch == ' ':
            self.press(' ')
        elif ch and ch in '+-*/':
            self.press(ch)
        elif ch == '=':
            self.press('=')
        elif ch and ch.upper() in '0123456789ABCDEF':
            self.press(ch.upper())
        else:
            return
        return 'break'

    def render(self):
        c = self.calc
        self.expr.config(text=c.expr_text())
        v = c.current_value()
        self.main.config(text=c.main_text(), fg=self.pal['bad'] if c.err else self.pal['ink'])
        sign = '-' if v < 0 else ''
        self.hexl.config(text='Hex: %s%X' % (sign, abs(v)))
        self.decl.config(text='Decimal: %d' % v)
        self.chkl.config(text='Checksum: %s' % hx(chk_of(v)))
        self.stl.config(text=c.err)
        self.render_hist()
        self.persist()

    def flash(self, btn, text='Copied'):
        old = btn['text']
        btn.config(text=text)
        self.root.after(1000, lambda: btn.config(text=old))

    def to_clip(self, s):
        self.root.clipboard_clear()
        self.root.clipboard_append(s)
        self.root.update()

    def paste(self):
        try:
            s = self.root.clipboard_get()
        except tk.TclError:
            s = ''
        self.calc.paste_text(s)
        self.render()

    def on_click(self, e):
        # clicking anywhere but a text box gives the keyboard back to the
        # calculator; what was typed in the text boxes is kept
        if e.widget.winfo_class() not in ('Entry', 'Spinbox'):
            self.root.focus_set()

    def on_paste_key(self, e):
        if e.widget.winfo_class() in ('Entry', 'Spinbox'):
            return                          # Ctrl+V in a text box pastes there as usual
        self.paste()
        return 'break'

    def copy_main(self):
        self.to_clip(fmt_v(self.calc.current_value()))
        self.flash(self.copy_btn)

    # -- checksum tool ------------------------------------------------------
    def chk_update(self, from_text):
        if self._lock:
            return
        try:
            skip = max(0, min(30, int(self.svar.get())))
        except ValueError:
            skip = 0
        text = self.cvar.get()
        # no padding while deleting, so a 0 can be removed (40 00 -> 40 0)
        pad = not (from_text and len(text) < len(self._chk_last))
        if from_text and re.search(r'[^0-9a-fxA-FX\s]', text):
            pos = self.cin.index('insert')
            bad = len(re.sub(r'[0-9a-fxA-FX\s]', '', text[:pos]))
            text = re.sub(r'[^0-9a-fxA-FX\s]', '', text)
            self._lock = True
            self.cvar.set(text)
            self._lock = False
            self.set_cursor(pos - bad)
        norm, out, msg = chk_run(text, skip, pad)
        if from_text and norm is not None and norm != text:
            # keep the cursor after the same character: tidy the text before it
            # the same way (a space right after the cursor counts, so 0| 7F -> 00| 7F)
            pos = self.cin.index('insert')
            nx = pos < len(text) and text[pos].isspace()
            if pad:
                q = max(0, len(chk_norm(text[:pos] + (' ' if nx else ''))) - (1 if nx else 0))
            else:
                q = len(chk_norm(text[:pos], False))
            self._lock = True
            self.cvar.set(norm)
            self._lock = False
            self.set_cursor(q)
        self.chk_msg = msg
        self.cout.config(text=out)
        self._chk_last = self.cvar.get()

    def set_cursor(self, q):
        # Tk moves the cursor after the text variable trace returns, so
        # place it once Tk has finished the edit.
        self.root.after_idle(lambda: self.cin.icursor(q))

    def chk_clear(self):
        self.chk_msg = ''
        self._chk_last = ''
        self._lock = True
        self.cvar.set('')
        self._lock = False
        self.cout.config(text='')
        self.cin.focus_set()

    def copy_full(self):
        if self.chk_msg:
            self.to_clip(self.chk_msg)
            self.flash(self.cfull)


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    app = App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
