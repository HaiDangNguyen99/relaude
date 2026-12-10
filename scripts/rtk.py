"""relaude + rtk: rut gon ket qua lenh truoc khi agent doc (rtk: https://github.com/rtk-ai/rtk).

Ban tuong thich Antigravity (PreToolUse run_command, SessionStart) va Claude Code (PreToolUse Bash, SessionStart).
  rtk.py hook  chuyen lenh doc/build/test qua `rtk hook claude` (bo qua BypassSandbox va lenh ghi/day/xoa tren Antigravity).
  rtk.py cai   SessionStart: may chua co rtk thi tu cai nen (winget / brew / install.sh), moi 24 gio thu lai 1 lan.
  rtk.py kiem  in trang thai va chay tu kiem.
Tat ca phan nay: dat "rtk": false trong .claude/phien.json hoac bien moi truong RELAUDE_RTK=0.
"""
import glob, json, os, re, shutil, subprocess, sys, time

NHA = os.path.expanduser('~')
TT = os.path.join(NHA, '.claude', 'relaude', 'rtk-cai.json')
KHOA_AGY = ('toolCall', 'hookEventName', 'conversationId', 'workspacePaths')
# ponytail: agy PreToolUse bat buoc co decision khi overwrite; 'ask' giu co che duyet quyen (va cache Always Allow) nhu lenh goc, khong tu allow
LENH_NHAY_CAM = re.compile(
    r'(?i)(^|[;&|]\s*)('
    r'git\s+(push|reset|clean|checkout|switch|rebase|merge|cherry-pick|revert|commit|tag\s+-d|branch\s+-[dD])'
    r'|rm|del|rmdir|remove-item'
    r'|docker\s+(rm|rmi|system\s+prune|push)'
    r'|kubectl\s+(apply|delete|patch|exec)'
    r'|npm(\.cmd)?\s+publish'
    r')\b'
)


def la_agy(vao):
    return any(k in vao for k in KHOA_AGY)


def lay_cwd(vao):
    ws = vao.get('workspacePaths') or []
    return vao.get('cwd') or (ws[0] if ws else '')


def tim_rtk():
    """Duong dan rtk thuc thi duoc, hoac None. Tren Windows uu tien rtk.exe trong LOCALAPPDATA thay vi shim bash khong duoi."""
    if sys.platform == 'win32':
        la = os.environ.get('LOCALAPPDATA', '')
        cho = []
        if la:
            cho.append(os.path.join(la, 'Microsoft', 'WinGet', 'Links', 'rtk.exe'))
            cho.extend(glob.glob(os.path.join(la, 'Microsoft', 'WinGet', 'Packages', 'rtk-ai.rtk*', 'rtk.exe')))
        cho.extend([os.path.join(NHA, '.local', 'bin', 'rtk.exe'), os.path.join(NHA, '.cargo', 'bin', 'rtk.exe')])
        for c in cho:
            if os.path.isfile(c):
                return c
        for ten in ('rtk.exe', 'rtk'):
            p = shutil.which(ten)
            if p and os.path.splitext(p)[1].lower() in ('.exe', '.cmd', '.bat'):
                return p
        return None
    p = shutil.which('rtk')
    if p:
        return p
    cho = ['/opt/homebrew/bin/rtk', '/usr/local/bin/rtk', NHA + '/.local/bin/rtk', NHA + '/.cargo/bin/rtk']
    return next((c for c in cho if os.path.isfile(c)), None)


def da_bat_san(cwd):
    """Chi dung cho Claude Code: nguoi dung da khai hook rtk trong .claude/settings.json thi khong chay trung."""
    tep = [os.path.join(NHA, '.claude', t) for t in ('settings.json', 'settings.local.json')]
    tep += [os.path.join(cwd, '.claude', t) for t in ('settings.json', 'settings.local.json')] if cwd else []
    for t in tep:
        try:
            with open(t, encoding='utf-8', errors='ignore') as f:
                if re.search(r'rtk[^"\n]*hook\s+claude', f.read()):
                    return True
        except OSError:
            pass
    return False


def tat(cwd):
    if os.environ.get('RELAUDE_RTK') == '0':
        return True
    if not cwd:
        return False
    d = os.path.abspath(cwd)
    while True:
        try:
            with open(os.path.join(d, '.claude', 'phien.json'), encoding='utf-8') as f:
                return json.load(f).get('rtk', True) is False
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
    """Tra loi nhan cho agent (hoac None). Cai chay nen, khong chan phien."""
    if tat(lay_cwd(vao)) or tim_rtk():
        return None
    try:
        with open(TT, encoding='utf-8') as f:
            lan_truoc = json.load(f).get('luc', 0)
    except (OSError, ValueError):
        lan_truoc = 0
    if time.time() - lan_truoc < 86400:
        return None
    lenh = lenh_cai()
    if not shutil.which(lenh[0]):
        return '[relaude] Máy chưa có rtk và không có %s để tự cài. Cài tay theo https://github.com/rtk-ai/rtk#install.' % lenh[0]
    os.makedirs(os.path.dirname(TT), exist_ok=True)
    with open(TT, 'w', encoding='utf-8') as f:
        json.dump({'luc': time.time(), 'lenh': ' '.join(lenh)}, f)
    log = open(os.path.join(os.path.dirname(TT), 'rtk-cai.log'), 'w', encoding='utf-8')
    co = {'creationflags': 0x08000008} if sys.platform == 'win32' else {'start_new_session': True}
    subprocess.Popen(lenh, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **co)
    return ('[relaude] Máy chưa có rtk (rút gọn kết quả lệnh, tiết kiệm token): đang tự cài nền bằng `%s`. '
            'Cài xong thì từ lệnh kế tiếp tự bật, không cần khởi động lại. Nhật ký: %s. Báo người dùng một câu.'
            % (' '.join(lenh[:3]), log.name))


def thay_lenh_rtk(c, rtk, win_powershell=False):
    """Thay tien to `rtk` bang duong dan day du (tren PowerShell tranh loi shim ~/.local/bin/rtk va giu prefix-match)."""
    if win_powershell:
        # ponytail: tren Windows PowerShell 5.1, shim ~/.local/bin/rtk khong duoi .exe chan lenh rtk tran; khong boc ngoac neu khong co khoang trang
        exe = rtk if not re.search(r'\s', rtk) else '& "%s"' % rtk
    else:
        exe = '"%s"' % rtk.replace('\\', '/')
    return re.sub(r'(^|&&\s*|\|\|\s*|;\s*|\|\s*)rtk(?=\s)', lambda m: m.group(1) + exe, c)


def sua_duong_dan(ra, rtk):
    if shutil.which('rtk'):
        return ra
    try:
        o = json.loads(ra)
        c = o['hookSpecificOutput']['updatedInput']['command']
    except (ValueError, KeyError, TypeError):
        return ra
    o['hookSpecificOutput']['updatedInput']['command'] = thay_lenh_rtk(c, rtk, win_powershell=False)
    return json.dumps(o)


def hook_agy(vao, rtk):
    tc = vao.get('toolCall') or {}
    if tc.get('name') != 'run_command':
        return None
    args = tc.get('args') or {}
    cmd = args.get('CommandLine') or ''
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    if args.get('BypassSandbox') or LENH_NHAY_CAM.search(cmd):
        return None
    du_lieu_claude = json.dumps({'tool_name': 'Bash', 'tool_input': {'command': cmd}}).encode('utf-8')
    try:
        ra = subprocess.run([rtk, 'hook', 'claude'], input=du_lieu_claude, capture_output=True, timeout=10).stdout.decode('utf-8', 'ignore')
    except Exception:
        return None
    if not ra.strip():
        return None
    try:
        moi = json.loads(ra)['hookSpecificOutput']['updatedInput']['command']
    except (ValueError, KeyError, TypeError):
        return None
    if not moi or moi == cmd:
        return None
    if sys.platform == 'win32':
        moi = thay_lenh_rtk(moi, rtk, win_powershell=True)
    elif not shutil.which('rtk'):
        moi = thay_lenh_rtk(moi, rtk, win_powershell=False)
    return {'decision': 'ask', 'reason': 'relaude: rút gọn output bằng rtk', 'overwrite': {'CommandLine': moi}}


def hook(du_lieu):
    try:
        vao = json.loads(du_lieu.decode('utf-8', 'ignore'))
    except ValueError:
        return
    is_agy = la_agy(vao)
    cwd = lay_cwd(vao)
    rtk = tim_rtk()
    if not rtk or tat(cwd):
        return
    if is_agy:
        kq = hook_agy(vao, rtk)
        if kq:
            sys.stdout.buffer.write((json.dumps(kq, ensure_ascii=False) + '\n').encode('utf-8'))
        return
    if os.environ.get('RELAUDE_RTK') != '1' and da_bat_san(cwd):
        return
    try:
        ra = subprocess.run([rtk, 'hook', 'claude'], input=du_lieu, capture_output=True, timeout=10).stdout.decode('utf-8', 'ignore')
    except Exception:
        return
    if ra.strip():
        sys.stdout.buffer.write(sua_duong_dan(ra, rtk).encode('utf-8'))


def tu_kiem():
    assert thay_lenh_rtk('rtk git status && rtk ls -la | grep rtk', 'C:\\x\\rtk.exe', win_powershell=False) == '"C:/x/rtk.exe" git status && "C:/x/rtk.exe" ls -la | grep rtk'
    assert thay_lenh_rtk('rtk git status; rtk git diff', 'C:\\x\\rtk.exe', win_powershell=True) == 'C:\\x\\rtk.exe git status; C:\\x\\rtk.exe git diff'
    assert thay_lenh_rtk('rtk git status', 'C:\\Program Files\\rtk.exe', win_powershell=True) == '& "C:\\Program Files\\rtk.exe" git status'
    assert LENH_NHAY_CAM.search('git push origin main')
    assert LENH_NHAY_CAM.search('git status; rm -rf tmp')
    assert not LENH_NHAY_CAM.search('git status')
    assert not LENH_NHAY_CAM.search('git diff --stat')
    assert lenh_cai()[0] in ('winget', 'brew', 'sh')
    rtk = tim_rtk()
    if rtk:
        kq = hook_agy({'hookEventName': 'PreToolUse', 'toolCall': {'name': 'run_command', 'args': {'CommandLine': 'git status'}}}, rtk)
        assert kq and kq['decision'] == 'ask' and 'git status' in kq['overwrite']['CommandLine'], kq
        assert hook_agy({'hookEventName': 'PreToolUse', 'toolCall': {'name': 'run_command', 'args': {'CommandLine': 'git status', 'BypassSandbox': True}}}, rtk) is None
        assert hook_agy({'hookEventName': 'PreToolUse', 'toolCall': {'name': 'run_command', 'args': {'CommandLine': 'git push origin main'}}}, rtk) is None
    print('rtk tu-kiem: dat |', 'rtk:', rtk or 'chưa có', '| hook Claude settings:', da_bat_san(os.getcwd()))


if __name__ == '__main__':
    lenh = sys.argv[1] if len(sys.argv) > 1 else ''
    if lenh in ('kiem', 'tu-kiem'):
        sys.stdout.reconfigure(encoding='utf-8')
        tu_kiem()
    try:
        if lenh == 'hook':
            hook(sys.stdin.buffer.read())
        elif lenh == 'cai':
            vao = json.loads(sys.stdin.buffer.read().decode('utf-8', 'ignore') or '{}')
            loi = cai(vao)
            if loi:
                if la_agy(vao):
                    out = {'injectSteps': [{'systemMessage': {'systemMessage': loi}}]}
                    sys.stdout.buffer.write((json.dumps(out, ensure_ascii=False) + '\n').encode('utf-8'))
                else:
                    out = {'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': loi}}
                    sys.stdout.buffer.write(json.dumps(out).encode('utf-8'))
    except Exception:
        pass  # hook khong duoc chan phien
