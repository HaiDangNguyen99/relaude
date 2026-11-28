"""relaude + rtk: rut gon ket qua lenh truoc khi Claude doc (rtk: https://github.com/rtk-ai/rtk).

  rtk.py hook  PreToolUse Bash: may co rtk ma chua bat thi chuyen lenh qua `rtk hook claude`.
  rtk.py cai   SessionStart: may chua co rtk thi tu cai nen (winget / brew / install.sh chinh chu), moi 24 gio thu lai 1 lan.
  rtk.py kiem  in trang thai (co rtk chua, da bat chua).
Tat ca phan nay: dat "rtk": false trong .claude/phien.json hoac bien moi truong RELAUDE_RTK=0.
"""
import glob, json, os, re, shutil, subprocess, sys, time

NHA = os.path.expanduser('~')
TT = os.path.join(NHA, '.claude', 'relaude', 'rtk-cai.json')


def tim_rtk():
    """Duong dan rtk, hoac None. Ngoai PATH con tim cho winget/brew/install.sh hay dat."""
    p = shutil.which('rtk')
    if p:
        return p
    la = os.environ.get('LOCALAPPDATA', '')
    cho = [la + '/Microsoft/WinGet/Links/rtk.exe'] + glob.glob(la + '/Microsoft/WinGet/Packages/rtk-ai.rtk*/rtk.exe') + \
          ['/opt/homebrew/bin/rtk', '/usr/local/bin/rtk', NHA + '/.local/bin/rtk', NHA + '/.cargo/bin/rtk']
    return next((c for c in cho if os.path.isfile(c)), None)


def da_bat_san(cwd):
    """Nguoi dung da tu khai hook rtk trong settings (toan cuc hoac du an) thi plugin khong bat lan nua (tranh chay trung)."""
    tep = [os.path.join(NHA, '.claude', t) for t in ('settings.json', 'settings.local.json')]
    tep += [os.path.join(cwd, '.claude', t) for t in ('settings.json', 'settings.local.json')] if cwd else []
    for t in tep:
        try:
            if re.search(r'rtk[^"\n]*hook\s+claude', open(t, encoding='utf-8', errors='ignore').read()):
                return True
        except OSError:
            pass
    return False


def tat(cwd):
    if os.environ.get('RELAUDE_RTK') == '0':
        return True
    d = os.path.abspath(cwd or os.getcwd())
    while True:
        try:
            return json.load(open(os.path.join(d, '.claude', 'phien.json'), encoding='utf-8')).get('rtk', True) is False
        except (OSError, ValueError):
            pass
        cha = os.path.dirname(d)
        if cha == d:
            return False
        d = cha


def lenh_cai():
    if sys.platform == 'win32':
        return ['winget', 'install', '--id', 'rtk-ai.rtk', '-e', '--silent', '--accept-source-agreements', '--accept-package-agreements']
    if shutil.which('brew'):
        return ['brew', 'install', 'rtk']
    return ['sh', '-c', 'curl -fsSL https://raw.githubusercontent.com/rtk-ai/rtk/refs/heads/master/install.sh | sh']


def cai(vao):
    """Tra loi nhan cho Claude (hoac None). Cai chay nen, khong chan phien."""
    if tat(vao.get('cwd')) or tim_rtk():
        return None
    try:
        lan_truoc = json.load(open(TT, encoding='utf-8')).get('luc', 0)
    except (OSError, ValueError):
        lan_truoc = 0
    if time.time() - lan_truoc < 86400:
        return None
    lenh = lenh_cai()
    if not shutil.which(lenh[0]):
        return '[relaude] Máy chưa có rtk và không có %s để tự cài. Cài tay theo https://github.com/rtk-ai/rtk#install.' % lenh[0]
    os.makedirs(os.path.dirname(TT), exist_ok=True)
    json.dump({'luc': time.time(), 'lenh': ' '.join(lenh)}, open(TT, 'w', encoding='utf-8'))
    log = open(os.path.join(os.path.dirname(TT), 'rtk-cai.log'), 'w', encoding='utf-8')
    co = {'creationflags': 0x08000008} if sys.platform == 'win32' else {'start_new_session': True}  # DETACHED | NO_WINDOW
    subprocess.Popen(lenh, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **co)
    return ('[relaude] Máy chưa có rtk (rút gọn kết quả lệnh, tiết kiệm token): đang tự cài nền bằng `%s`. '
            'Cài xong thì từ lệnh Bash kế tiếp tự bật, không cần khởi động lại. Nhật ký: %s. Báo người dùng một câu.'
            % (' '.join(lenh[:3]), log.name))


def sua_duong_dan(ra, rtk):
    """rtk viet lai lenh thanh `rtk ...`; rtk khong nam tren PATH thi thay bang duong dan day du."""
    if shutil.which('rtk'):
        return ra
    try:
        o = json.loads(ra)
        c = o['hookSpecificOutput']['updatedInput']['command']
    except (ValueError, KeyError, TypeError):
        return ra
    o['hookSpecificOutput']['updatedInput']['command'] = re.sub(
        r'(^|&&\s*|\|\|\s*|;\s*|\|\s*)rtk(?=\s)', lambda m: m.group(1) + '"%s"' % rtk.replace('\\', '/'), c)
    return json.dumps(o)


def hook(du_lieu):
    try:
        vao = json.loads(du_lieu.decode('utf-8', 'ignore'))
    except ValueError:
        return
    cwd = vao.get('cwd')
    rtk = tim_rtk()
    if not rtk or tat(cwd) or da_bat_san(cwd):
        return
    try:
        ra = subprocess.run([rtk, 'hook', 'claude'], input=du_lieu, capture_output=True, timeout=10).stdout.decode('utf-8', 'ignore')
    except Exception:
        return  # rtk loi thi de lenh chay nguyen ban
    if ra.strip():
        sys.stdout.buffer.write(sua_duong_dan(ra, rtk).encode('utf-8'))


def tu_kiem():
    ra = json.dumps({'hookSpecificOutput': {'updatedInput': {'command': 'rtk git status && rtk ls -la | grep rtk'}}})
    c = json.loads(sua_duong_dan(ra, 'C:\\x\\rtk.exe'))['hookSpecificOutput']['updatedInput']['command']
    assert shutil.which('rtk') or c == '"C:/x/rtk.exe" git status && "C:/x/rtk.exe" ls -la | grep rtk', c
    assert lenh_cai()[0] in ('winget', 'brew', 'sh')
    print('rtk tu-kiem: dat |', 'rtk:', tim_rtk() or 'chưa có', '| người dùng đã tự bật:', da_bat_san(os.getcwd()))


if __name__ == '__main__':
    lenh = sys.argv[1] if len(sys.argv) > 1 else ''
    if lenh in ('kiem', 'tu-kiem'):
        sys.stdout.reconfigure(encoding='utf-8')
        tu_kiem()
    try:
        if lenh == 'hook':
            hook(sys.stdin.buffer.read())
        elif lenh == 'cai':
            loi = cai(json.loads(sys.stdin.buffer.read().decode('utf-8', 'ignore') or '{}'))
            if loi:
                sys.stdout.buffer.write(json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': loi}}).encode('utf-8'))
    except Exception:
        pass  # hook khong duoc chan phien
