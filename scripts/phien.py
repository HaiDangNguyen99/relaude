"""relaude: bo nho giua cac phien cho Claude Code, Codex va Antigravity (agy), khong goi AI.

Claude Code va Codex (cung dang hook; Codex: ~/.codex/hooks.json, xem README):
  UserPromptSubmit -> do     do context, nhac viet ban giao khi gan nguong compact, luu ban tom tat compact
  PreCompact       -> truoc  chup 5 tin gan nhat cua nguoi dung, chep ban giao
  SessionStart     -> nap    startup: muc luc N phien gan nhat; compact/clear: nap ban giao + anh chup cua dung phien
  Stop             -> ket    ghi de nhat ky phien _doi/nhat-ky-phien/<ngay>_<ma8>.md
Antigravity (agy/hooks.json, khong co PreCompact):
  SessionStart -> nap, PreInvocation -> do (1 lan/luot, nhan CHECKPOINT sau compact roi nap lai), Stop -> ket

Cau hinh: ~/.claude/relaude/cau-hinh.json (chung tren may) roi <du an>/.claude/phien.json (xem README).
"""
import calendar, glob, hashlib, json, os, re, shutil, sys, time, unicodedata

# nguong, cua_so = 0: tu do (xem tu_do)
MAC_DINH = {'nguong': 0, 'cua_so': 0, 'mui_gio': 7, 'so_phien': 5, 'nhac_do_truoc': False,
            'dong_cuoi': 'context', 'tim_them': [], 'tat': False, 'nhac_lai': 10,
            'thu_muc_ban_giao': '', 'nap_theo_tu_khoa': []}
CAU_HINH_CHUNG = os.path.expanduser('~/.claude/relaude/cau-hinh.json')  # cau hinh chung tren may, phien.json du an de len
DUOI = 4_000_000  # chi doc 4 MB cuoi transcript
SUA_TEP = ('Write', 'Edit', 'MultiEdit', 'NotebookEdit')
SUA_TEP_AGY = ('write_file', 'edit_file')
# ponytail: khoa nhan dien payload protojson camelCase cua Antigravity hooks.json
KHOA_AGY = ('conversationId', 'transcriptPath', 'workspacePaths', 'hookEventName')
PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def la_agy(vao):
    return any(k in vao for k in KHOA_AGY)


def chuan_hoa_vao(vao):
    """Tra ve (vao_da_chuan_hoa, is_agy) de dung chung logic cho Antigravity va Claude Code."""
    is_agy = la_agy(vao)
    if not is_agy:
        out = dict(vao)
        if 'rollout-' in out.get('transcript_path', ''):  # Codex: UUIDv7, 8 ky tu dau la gio -> lay 8 ky tu ngau nhien cuoi
            out['session_id'] = out.get('session_id', '').replace('-', '')[-8:]
        return out, False
    ws = vao.get('workspacePaths') or []
    cwd = vao.get('cwd') or (ws[0] if ws else '')
    out = dict(vao)
    out['session_id'] = vao.get('session_id') or vao.get('conversationId') or ''
    out['transcript_path'] = vao.get('transcript_path') or vao.get('transcriptPath') or ''
    out['cwd'] = cwd
    if 'source' not in out and vao.get('hookEventName') == 'SessionStart':
        out['source'] = 'startup'
    return out, True


def doc_vao():
    try:
        return json.loads(sys.stdin.buffer.read().decode('utf-8', 'ignore'))  # Windows: stdin cp1252 lam hong chu Viet
    except Exception:
        return {}


def mac_dinh():
    """MAC_DINH + cau hinh chung tren may (~/.claude/relaude/cau-hinh.json, neu co)."""
    try:
        with open(CAU_HINH_CHUNG, encoding='utf-8') as f:
            return {**MAC_DINH, **json.load(f)}
    except Exception:
        return dict(MAC_DINH)


def tim_cau_hinh(vao, bat_buoc_goc=False):
    """(goc, cau_hinh): thu muc gan nhat co .claude/phien.json, khong co thi thu muc du an."""
    ws = vao.get('workspacePaths') or []
    goc_tho = os.environ.get('CLAUDE_PROJECT_DIR') or vao.get('cwd') or (ws[0] if ws else '')
    if not goc_tho:
        if bat_buoc_goc:
            return None, mac_dinh()  # tranh ghi _doi/ vao chinh thu muc plugin khi khong co workspace
        goc_tho = os.getcwd()
    bat_dau = os.path.abspath(goc_tho)
    d = bat_dau
    while True:
        tep = os.path.join(d, '.claude', 'phien.json')
        if os.path.isfile(tep):
            try:
                with open(tep, encoding='utf-8') as f:
                    ch = json.load(f)
            except Exception:
                ch = {}
            return d.replace('\\', '/'), {**mac_dinh(), **ch}
        cha = os.path.dirname(d)
        if cha == d:
            return bat_dau.replace('\\', '/'), mac_dinh()
        d = cha


def dong_cuoi_tep(duong_dan):
    with open(duong_dan, 'rb') as f:
        f.seek(0, os.SEEK_END)
        n = f.tell()
        f.seek(max(0, n - DUOI))
        return f.read().decode('utf-8', 'ignore').splitlines()


def gio(ch, fmt='%d/%m %H:%M', epoch=None):
    return time.strftime(fmt, time.gmtime((time.time() if epoch is None else epoch) + ch['mui_gio'] * 3600))


def gio_iso(ts, ch):
    try:
        return gio(ch, epoch=calendar.timegm(time.strptime(ts[:19], '%Y-%m-%dT%H:%M:%S')))
    except Exception:
        return ts[:16]


def bo_rieng_tu(s):
    return re.sub(r'<private>.*?</private>', '[riêng tư]', s, flags=re.S)


def bam(p):
    try:
        with open(p, 'rb') as f:
            return hashlib.sha1(f.read()).hexdigest()[:12]
    except OSError:
        return None


def tep_da_doi(goc, phien):
    """Tep phien nay da sua ma noi dung khac lan cuoi phien nay sua: luong khac hoac lenh shell da doi."""
    try:
        with open('%s/_doi/nhat-ky-phien/dau-tep_%s.json' % (goc, phien), encoding='utf-8') as f:
            dau = json.load(f)
    except Exception:
        return []
    return [p for p, h in dau.items() if h != bam(p)]


def so(t):
    return format(t, ',').replace(',', '.')


def do_token(dong):
    for d in reversed(dong):
        if '"usage"' in d and '"isSidechain":true' not in d:
            try:
                u = json.loads(d)['message']['usage']
                return u.get('input_tokens', 0) + u.get('cache_creation_input_tokens', 0) + u.get('cache_read_input_tokens', 0)
            except Exception:
                continue
        if '"token_count"' in d and '"last_token_usage"' in d:
            try:
                return int(json.loads(d)['payload']['info']['last_token_usage']['input_tokens'])
            except Exception:
                continue
        if '"input_tokens"' in d or '"cache_read_tokens"' in d:
            try:
                o = json.loads(d)
                if o.get('type') in ('PLANNER_RESPONSE', 'CHECKPOINT') and (
                    isinstance(o.get('input_tokens'), int) or isinstance(o.get('cache_read_tokens'), int)
                ):
                    return int(o.get('input_tokens') or 0) + int(o.get('cache_read_tokens') or 0)
            except Exception:
                continue
    return None


def chu_nguoi_dung(d):
    """Dong transcript -> (timestamp, chu nguoi dung go) hoac None."""
    if '"type":"user"' in d and '"toolUseResult"' not in d and '"isCompactSummary":true' not in d and '"isMeta":true' not in d:
        try:
            o = json.loads(d)
        except Exception:
            return None
        c = o.get('message', {}).get('content')
        if isinstance(c, list):
            c = '\n'.join(x.get('text', '') for x in c if isinstance(x, dict) and x.get('type') == 'text')
        if not isinstance(c, str) or not c.strip():
            return None
        m = re.findall(r'<message[^>]*from="human"[^>]*>(.*?)</message>', c, re.S)
        if m:
            c = '\n'.join(m)
        elif c.lstrip().startswith('<'):
            return None
        return o.get('timestamp', ''), bo_rieng_tu(c.strip())[:1500]
    if '"item_completed"' in d and '"UserMessage"' in d:
        try:
            o = json.loads(d)
            it = o['payload']['item']
        except Exception:
            return None
        if it.get('type') != 'UserMessage':
            return None
        c = '\n'.join(x.get('text', '') for x in it.get('content') or [] if isinstance(x, dict) and x.get('type') == 'text').strip()
        if not c or c.startswith('<') or c.startswith('# AGENTS.md'):
            return None
        return o.get('timestamp', ''), bo_rieng_tu(c)[:1500]
    if '"USER_INPUT"' in d and '"USER_EXPLICIT"' in d:
        try:
            o = json.loads(d)
        except Exception:
            return None
        if o.get('type') != 'USER_INPUT' or o.get('source') != 'USER_EXPLICIT':
            return None
        c = o.get('content')
        if not isinstance(c, str) or not c.strip():
            return None
        m = re.findall(r'<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>', c, re.S)
        if m:
            c = '\n'.join(x.strip() for x in m if x.strip())
        else:
            c = re.split(r'<ADDITIONAL_METADATA>|<USER_SETTINGS_CHANGE>', c, maxsplit=1)[0].strip()
            if not c or c.startswith('<'):
                return None
        return o.get('created_at', ''), bo_rieng_tu(c.strip())[:1500]
    return None


def chu_tra_loi(d):
    """Dong assistant / PLANNER_RESPONSE -> chu tra loi, khong co thi None."""
    if '"type":"assistant"' in d:
        try:
            nd = json.loads(d)['message']['content']
        except Exception:
            return None
        chu = []
        for x in nd if isinstance(nd, list) else []:
            if x.get('type') == 'text' and x.get('text', '').strip():
                chu.append(x['text'])
            elif x.get('type') == 'tool_use' and re.search(r'(post_message|reply)$', x.get('name', '')):
                chu.append(str(x.get('input', {}).get('text', '')))
        s = ' '.join(c.strip() for c in chu if c.strip())
        return bo_rieng_tu(s) if s else None
    if '"item_completed"' in d and '"AgentMessage"' in d:
        try:
            it = json.loads(d)['payload']['item']
        except Exception:
            return None
        if it.get('type') != 'AgentMessage' or it.get('phase') == 'commentary':  # chi lay cau tra loi cuoi
            return None
        s = ' '.join(x.get('text', '').strip() for x in it.get('content') or [] if isinstance(x, dict) and x.get('text', '').strip())
        return bo_rieng_tu(s) if s else None
    if '"PLANNER_RESPONSE"' in d:
        try:
            o = json.loads(d)
        except Exception:
            return None
        if o.get('type') != 'PLANNER_RESPONSE':
            return None
        c = o.get('content')
        if isinstance(c, str) and c.strip():
            return bo_rieng_tu(c.strip())
    return None


def lich_su(duong_dan):
    """[(timestamp, tin nguoi dung, cau tra loi cuoi cua luot do)] - khong goi AI."""
    luot = []
    for d in dong_cuoi_tep(duong_dan):
        t = chu_nguoi_dung(d)
        if t:
            luot.append([t[0], t[1], ''])
            continue
        r = chu_tra_loi(d)
        if r and luot:
            luot[-1][2] = r
    return luot


def tin_nguoi_dung(duong_dan, n=5):
    return [(t, c) for t, c, _ in lich_su(duong_dan)][-n:]


def tep_cua_phien(cac_goc, mau, phien):
    if not phien:
        return []
    kq = []
    for g in cac_goc:
        for t in glob.glob('%s/%s' % (g, mau)):
            try:
                if phien in os.path.basename(t):
                    kq.append(t)
                else:
                    with open(t, encoding='utf-8', errors='ignore') as f:
                        if phien in f.read(400):
                            kq.append(t)
            except OSError:
                pass
    return sorted(kq, key=os.path.getmtime, reverse=True)


def noi_ban_giao(ch):
    """Thu muc tim ban giao: thu_muc_ban_giao (noi ghi moi), goc du an, thu_muc_ban_giao/cu."""
    t = ('/' + ch['thu_muc_ban_giao'].strip('/')) if ch['thu_muc_ban_giao'] else ''
    return list(dict.fromkeys([t, '', t + '/cu' if t else '']))


def ban_giao_cua_phien(goc, ch, phien):
    return tep_cua_phien([g + n for g in [goc] + list(ch['tim_them']) for n in noi_ban_giao(ch)], 'ban-giao_*.md', phien)


def nap_theo_tu_khoa(tin, goc, ch):
    """phien.json "nap_theo_tu_khoa": [{"tu_khoa": [...], "tep": "...", "dau": "<!-- a -->", "cuoi": "<!-- /a -->", "loi": "..."}].
    Tin nguoi dung co mot tu khoa thi nap tep (hoac doan giua dau..cuoi) vao context."""
    tin, ra = unicodedata.normalize('NFC', tin or '').lower(), ''
    for m in ch['nap_theo_tu_khoa']:
        if not any(unicodedata.normalize('NFC', k).lower() in tin for k in m.get('tu_khoa', [])):
            continue
        tep = m.get('tep', '')
        tep = tep if os.path.isabs(tep) else '%s/%s' % (goc, tep)
        try:
            with open(tep, encoding='utf-8') as f:
                nd = f.read()
            if m.get('dau'):
                nd = nd.split(m['dau'])[1].split(m.get('cuoi') or m['dau'])[0]
        except (OSError, IndexError):
            ra += '\n[relaude] Không đọc được tệp tham chiếu %s.' % tep
            continue
        ra += '\n%s\n%s' % (m.get('loi', '[relaude] Tệp tham chiếu %s:' % tep), nd.strip()[:20000])
    return ra


def luu_tom_tat(dong, goc):
    """Luu ban tom tat compact moi nhat cua Claude Code (moi ban mot lan)."""
    tom_tat = None
    for d in dong:
        if '"subtype":"compact_boundary"' in d:
            tom_tat = None
        elif '"isCompactSummary":true' in d:
            tom_tat = d
    if not tom_tat:
        return None
    o = json.loads(tom_tat)
    thu_muc = goc + '/_doi/tom-tat-compact'
    ra = '%s/tom-tat-compact_%s_%s.md' % (thu_muc, o.get('timestamp', '')[:16].replace(':', '').replace('-', ''), o.get('uuid', '')[:8])
    if os.path.exists(ra):
        return None
    c = o['message']['content']
    if isinstance(c, list):
        c = '\n'.join(x.get('text', '') for x in c if isinstance(x, dict))
    os.makedirs(thu_muc, exist_ok=True)
    with open(ra, 'w', encoding='utf-8') as f:
        f.write(c)
    return ra


def luu_tom_tat_agy(dong, tr_path, goc):
    """Phat hien ban ghi CHECKPOINT moi nhat cua Antigravity va luu ban tom tat (uu tien transcript_full.jsonl)."""
    cp = None
    for d in reversed(dong):
        if '"CHECKPOINT"' not in d:
            continue
        try:
            o = json.loads(d)
        except Exception:
            continue
        if o.get('type') == 'CHECKPOINT':
            cp = o
            break
    if not cp:
        return -1, None
    step = int(cp.get('step_index', 0))
    ts = (cp.get('created_at') or '')[:16].replace(':', '').replace('-', '')
    thu_muc = goc + '/_doi/tom-tat-compact'
    ra = '%s/tom-tat-compact_%s_s%d.md' % (thu_muc, ts or 'agy', step)
    if os.path.exists(ra):
        return step, None
    c = cp.get('content') or ''
    if 'content' in (cp.get('truncated_fields') or []) and tr_path:
        day_du = os.path.join(os.path.dirname(tr_path), 'transcript_full.jsonl')
        if os.path.isfile(day_du):
            try:
                with open(day_du, encoding='utf-8', errors='ignore') as f:
                    for line in f:
                        if '"CHECKPOINT"' in line and ('"step_index":%d' % step) in line:
                            full_o = json.loads(line)
                            if full_o.get('type') == 'CHECKPOINT' and int(full_o.get('step_index', -1)) == step:
                                c = full_o.get('content') or c
                                break
            except Exception:
                pass
    if not isinstance(c, str) or not c.strip():
        return step, None
    os.makedirs(thu_muc, exist_ok=True)
    with open(ra, 'w', encoding='utf-8') as f:
        f.write(bo_rieng_tu(c))
    return step, ra


def dem_luot(goc, phien):
    """So luot nguoi dung da go trong phien (giu dinh dang {phien: int} tuong thich Claude Code)."""
    tep = goc + '/_doi/relaude-trang-thai.json'
    try:
        with open(tep, encoding='utf-8') as f:
            tt = json.load(f)
    except Exception:
        tt = {}
    tt[phien] = (tt.pop(phien, 0) if isinstance(tt.get(phien), int) else 0) + 1
    os.makedirs(goc + '/_doi', exist_ok=True)
    with open(tep, 'w', encoding='utf-8') as f:
        json.dump(dict(list(tt.items())[-50:]), f)
    return tt[phien]


def da_nhac_agy(goc, phien, so_tin):
    """True neu luot (so_tin) nay da nhac sap nen; chua thi ghi lai va tra False."""
    tep = goc + '/_doi/relaude-agy-nhac.json'
    try:
        with open(tep, encoding='utf-8') as f:
            tt = json.load(f)
    except Exception:
        tt = {}
    if tt.get(phien) == so_tin:
        return True
    tt.pop(phien, None)
    tt[phien] = so_tin
    os.makedirs(goc + '/_doi', exist_ok=True)
    with open(tep, 'w', encoding='utf-8') as f:
        json.dump(dict(list(tt.items())[-50:]), f)
    return False


def cap_nhat_tt_agy(goc, phien, so_tin, cp_step):
    """Theo doi rieng so USER_INPUT va step CHECKPOINT de PreInvocation chi chay 1 lan/luot hoac ngay sau compact."""
    tep = goc + '/_doi/relaude-agy-trang-thai.json'
    try:
        with open(tep, encoding='utf-8') as f:
            tt = json.load(f)
    except Exception:
        tt = {}
    cu = tt.pop(phien, None)
    da_thay = isinstance(cu, dict)
    if not da_thay:
        cu = {'tin': 0, 'cp': -1}
    vua_nen = da_thay and cp_step > cu.get('cp', -1)
    trung_luot = cu.get('tin', 0) > 0 and so_tin == cu.get('tin', 0) and not vua_nen
    tt[phien] = {'tin': so_tin, 'cp': max(cu.get('cp', -1), cp_step)}
    os.makedirs(goc + '/_doi', exist_ok=True)
    with open(tep, 'w', encoding='utf-8') as f:
        json.dump(dict(list(tt.items())[-50:]), f)
    return trung_luot, vua_nen


def khung_ban_giao(vao, goc, ch, phien):
    """May tu dung khung ban giao tu nhat ky (tin + ket qua + tep), agent chi dien phan can suy nghi."""
    co_san = ban_giao_cua_phien(goc, ch, phien)
    if co_san:
        return co_san[0]
    thu_muc = goc + noi_ban_giao(ch)[0]
    os.makedirs(thu_muc, exist_ok=True)
    ra = '%s/ban-giao_%s_%s.md' % (thu_muc, gio(ch, '%d-%m'), phien)
    try:
        su_kien_ket(vao, goc, ch)
        with open(glob.glob('%s/_doi/nhat-ky-phien/*_%s.md' % (goc, phien))[0], encoding='utf-8') as f:
            nk = f.read()
    except Exception:
        nk = ''
    with open(ra, 'w', encoding='utf-8') as f:
        f.write(
            '# Bàn giao phiên %s, %s\n\n## Đang làm\n(điền: việc đang dở, câu người dùng vừa giao)\n\n## Đã chốt\n(điền)\n\n'
            '## Bước tiếp\n(điền)\n\n## Bẫy đã gặp\n(tùy chọn, 1-2 dòng: cách đã thử, vì sao hỏng, khi nào đáng thử lại; trống thì xóa mục này)\n\n## Cấu hình dễ nhầm\n(điền: cổng, đường dẫn, lệnh hay sai)\n\n## Máy tự chép từ nhật ký (xóa dòng không cần)\n%s\n'
            % (phien, gio(ch, '%d/%m/%Y %H:%M'), nk.split('\n', 3)[-1][:6000]))
    return ra


def tu_do(ch, t, dong=(), kho=None, is_agy=False):
    """Tu xac dinh nguong compact va cua so context neu .claude/phien.json khong khai bao."""
    cs = [int(n) for d in dong for n in re.findall(r'"model_context_window":(\d+)', d)]
    if cs:  # Codex: rollout ghi san cua so; nguong = model_auto_compact_token_limit / cua so
        ch['cua_so'] = ch['cua_so'] or cs[-1]
        try:
            with open(os.path.expanduser('~/.codex/config.toml'), encoding='utf-8') as f:
                han = int(re.search(r'(?m)^model_auto_compact_token_limit\s*=\s*([\d_]+)', f.read()).group(1).replace('_', ''))
            ch['nguong'] = ch['nguong'] or max(1, min(100, round(han * 100 / ch['cua_so'])))
        except Exception:
            ch['nguong'] = ch['nguong'] or 90
        return
    kho = kho or os.path.expanduser('~/.claude/relaude/cua-so.json')
    khai_nguong = bool(ch['nguong'])
    try:
        ch['nguong'] = ch['nguong'] or int(os.environ.get('CLAUDE_AUTOCOMPACT_PCT_OVERRIDE') or 80)
    except ValueError:
        ch['nguong'] = 80
    if ch['cua_so'] and not is_agy:
        return
    try:
        with open(kho, encoding='utf-8') as f:
            hoc = json.load(f)
    except Exception:
        hoc = {}
    ds_model = [m for d in dong for m in re.findall(r'"model":"(claude-[^"]+)"', d[:2000])]
    if not ds_model and is_agy:
        ds_model = [m for d in dong for m in re.findall(r'"model":"([^"]+)"', d[:2000])]
    model = (ds_model or ['?'])[-1]
    nen = [int(n) for d in dong for n in re.findall(r'"trigger":"auto","preTokens":(\d+)', d)]
    if not nen and is_agy:
        for d in dong:
            if '"CHECKPOINT"' in d:
                try:
                    o = json.loads(d)
                    if o.get('type') == 'CHECKPOINT':
                        tong = int(o.get('input_tokens') or 0) + int(o.get('cache_read_tokens') or 0)
                        if tong > 0:
                            nen.append(tong)
                except Exception:
                    pass
    if is_agy and not model.startswith('claude-'):
        # agy khong bao cua so: giu 1M (hoac cua_so khai) va hoc diem nen that tu CHECKPOINT -> nguong = diem / cua so
        ch['cua_so'] = ch['cua_so'] or 1_000_000
        if nen and hoc.get('agy:' + model) != nen[-1]:
            hoc['agy:' + model] = nen[-1]
            os.makedirs(os.path.dirname(kho), exist_ok=True)
            with open(kho, 'w', encoding='utf-8') as f:
                json.dump(hoc, f)
        if hoc.get('agy:' + model) and not khai_nguong:
            ch['nguong'] = max(6, min(100, round(hoc['agy:' + model] * 100 / ch['cua_so'])))
        return
    if ch['cua_so']:
        return
    diem = 200_000 * ch['nguong'] / 100
    if nen:
        moi = 1_000_000 if nen[-1] > diem + 20_000 else 200_000
        if hoc.get(model) != moi:
            hoc[model] = moi
            os.makedirs(os.path.dirname(kho), exist_ok=True)
            with open(kho, 'w', encoding='utf-8') as f:
                json.dump(hoc, f)
    ch['cua_so'] = hoc.get(model) or (200_000 if t <= diem else 1_000_000)


def nap_sau_compact(nguon, goc, ch, phien):
    loi = ''
    doi = tep_da_doi(goc, phien)
    if doi:
        loi += ('[relaude] Các tệp này đã đổi sau lần cuối phiên này sửa (luồng khác hoặc lệnh shell). Đọc lại trước khi làm theo '
                '"Bước tiếp" trong bàn giao:\n%s\n\n' % '\n'.join('- ' + p for p in doi))
    chup = tep_cua_phien([goc + '/_doi/tom-tat-compact'], 'truoc-compact_*.md', phien)
    if chup:
        with open(chup[0], encoding='utf-8', errors='ignore') as f:
            noi_dung = f.read()[:8000]
        loi += '[relaude] Ảnh chụp ngay trước lần %s này, %s:\n\n%s\n\n' % (nguon, chup[0], noi_dung)
    bg = ban_giao_cua_phien(goc, ch, phien)
    if bg:
        with open(bg[0], encoding='utf-8', errors='ignore') as f:
            noi_dung = f.read()[:20000]
        loi += ('[relaude] Context vừa được làm sạch (%s). Làm tiếp theo tệp bàn giao của phiên này %s, không hỏi lại những gì tệp đã ghi:\n\n%s'
                % (nguon, bg[0], noi_dung))
    return loi or None


def tin_moi(vao, dong):
    """Tin nguoi dung vua go: prompt (Claude, Codex) hoac tin cuoi trong transcript (agy)."""
    if vao.get('prompt'):
        return vao['prompt']
    for d in reversed(dong):
        c = chu_nguoi_dung(d)
        if c:
            return c[1]
    return ''


def su_kien_do(vao, goc, ch, is_agy=False):
    phien = vao.get('session_id', '')[:8]
    tr_path = vao.get('transcript_path', '')
    try:
        dong = dong_cuoi_tep(tr_path) if tr_path else []
    except Exception:
        dong = []
    vua_nen, so_tin = False, 0
    if is_agy:
        # ponytail: Antigravity khong co UserPromptSubmit/PreCompact; dung PreInvocation va loc trung trong phien
        so_tin = sum(1 for d in dong if chu_nguoi_dung(d))
        try:
            cp_step, ra = luu_tom_tat_agy(dong, tr_path, goc)
        except Exception:
            cp_step, ra = -1, None
        trung_luot, vua_nen = cap_nhat_tt_agy(goc, phien or 'khong-ro', so_tin, cp_step)
        if trung_luot:  # cung luot: van do, chi nhac khi vua cham nguong va chua nhac o luot nay
            t = do_token(dong)
            if t is None:
                return None
            tu_do(ch, t, dong, is_agy=True)
            if t * 100 / ch['cua_so'] < ch['nguong'] - 5 or da_nhac_agy(goc, phien, so_tin):
                return None
    else:
        try:
            ra = luu_tom_tat(dong, goc)
        except Exception:
            ra = None
    t, loi = do_token(dong), ''
    luot = dem_luot(goc, phien) if phien else 1
    tai_lai = nap_sau_compact('compact', goc, ch, phien) if (is_agy and vua_nen) else None
    if t is not None:
        tu_do(ch, t, dong, is_agy=is_agy)
        p = t * 100 / ch['cua_so']
        sap_nen = p >= ch['nguong'] - 5
        day_du = luot % ch['nhac_lai'] == 1 or ra or vua_nen or sap_nen
        if not day_du:
            loi = 'Context: %s token, %.0f%%%s.' % (so(t), p, '' if ch['dong_cuoi'] == 'tat' else ' (ghi cuối câu trả lời như đã dặn)')
            return '[relaude] ' + loi + nap_theo_tu_khoa(tin_moi(vao, dong), goc, ch)
        loi = 'Context phiên này: %.0f%% (%s / %s token), ngưỡng compact %d%%.' % (p, so(t), so(ch['cua_so']), ch['nguong'])
        if ch['dong_cuoi'] == 'context':
            loi += ' Ghi dòng "Context: %s token, %.0f%%" ở cuối mọi câu trả lời.' % (so(t), p)
        elif ch['dong_cuoi'] == 'day_du':
            loi += (' Cuối mọi câu trả lời ghi hai dòng: "Kiến thức và skill đã áp dụng: ..." rồi "Context luồng này: %s token, %.0f%%".'
                    % (so(t), p))
        if sap_nen:
            if is_agy:
                da_nhac_agy(goc, phien, so_tin)
            bg = khung_ban_giao(vao, goc, ch, phien)
            loi += (' SẮP TỰ NÉN: ngay lượt này hoàn thiện tệp bàn giao %s (máy đã viết sẵn khung từ nhật ký; điền các mục "(điền)", '
                    'xóa dòng thừa, dưới 60 dòng). Sau khi nén, hook nạp lại đúng tệp này.' % bg)
    elif is_agy and ch['dong_cuoi'] != 'tat':
        loi = 'Context: chưa đo được (lượt đầu, transcript chưa có số token).'
        if ch['dong_cuoi'] == 'day_du':
            loi += ' Cuối mọi câu trả lời ghi hai dòng: "Kiến thức và skill đã áp dụng: ..." rồi "Context luồng này: chưa đo".'
        else:
            loi += ' Ghi dòng "Context: chưa đo" ở cuối câu trả lời.'
    if ra:
        loi += ' Vừa compact: bản tóm tắt lưu ở %s.' % ra
    if ch['nhac_do_truoc']:
        loi = ('Trước khi trả lời về số liệu, nguyên nhân, trạng thái: chạy lệnh đo hoặc mở tệp trước; chưa đo được thì nói "chưa đo". '
               + loi)
    loi += nap_theo_tu_khoa(tin_moi(vao, dong), goc, ch)
    kq = ('[relaude] ' + loi.strip()) if loi.strip() else ''
    if tai_lai:
        kq = (tai_lai + '\n\n' + kq).strip() if kq else tai_lai
    return kq or None


def muc_luc(goc, ch, phien, is_agy=False):
    thu_muc = goc + '/_doi/nhat-ky-phien'
    tep = [t for t in sorted(glob.glob(thu_muc + '/*.md'), key=os.path.getmtime, reverse=True) if phien not in t][:ch['so_phien']]
    if not tep:
        return None
    dong = []
    for t in tep:
        with open(t, encoding='utf-8', errors='ignore') as f:
            s = f.read()
        m = re.search(r'^Mở đầu: (.*)$', s, re.M)
        k = re.search(r'## Tệp đã tạo hoặc sửa \((\d+)\)', s)
        dong.append('- %s | %s | %s tệp sửa | %s' % (gio(ch, epoch=os.path.getmtime(t)), (m.group(1) if m else '')[:120],
                                                    k.group(1) if k else 0, os.path.basename(t)))
    if is_agy:
        script_tim = os.path.join(PLUGIN_ROOT, 'scripts', 'phien.py').replace('\\', '/')
        goi_y_tim = 'python "%s" tim "<từ khóa>"' % script_tim
    else:
        goi_y_tim = 'grep -ri "<từ khóa>" "%s"' % thu_muc
    return ('[relaude] %d phiên gần nhất ở dự án này (mới nhất trước). Chỉ mở tệp trong %s khi việc mới liên quan; '
            'tìm việc cũ: %s:\n%s' % (len(dong), thu_muc, goi_y_tim, '\n'.join(dong)))


def su_kien_nap(vao, goc, ch, is_agy=False):
    nguon, phien = vao.get('source', ''), vao.get('session_id', '')[:8]
    if nguon == 'startup' or (is_agy and not nguon):
        return muc_luc(goc, ch, phien or '-', is_agy=is_agy)
    if nguon not in ('clear', 'compact'):
        return None
    return nap_sau_compact(nguon, goc, ch, phien)


def su_kien_truoc(vao, goc, ch):
    thu_muc = goc + '/_doi/tom-tat-compact'
    os.makedirs(thu_muc, exist_ok=True)
    luc, phien = gio(ch, '%Y%m%d-%H%M'), vao.get('session_id', 'khong-ro')[:8]
    su_kien_ket(vao, goc, ch)
    bg = [khung_ban_giao(vao, goc, ch, phien)]
    if bg:
        shutil.copy2(bg[0], '%s/ban-giao_truoc-compact_%s_%s.md' % (thu_muc, phien, luc))
    dong = ['# Ảnh chụp trước compact %s (phiên %s, máy tự ghi)' % (luc, phien), '', '## 5 tin gần nhất của người dùng']
    dong += ['- %s: %s' % (gio_iso(t, ch), c) for t, c in tin_nguoi_dung(vao['transcript_path'])]
    with open('%s/truoc-compact_%s_%s.md' % (thu_muc, phien, luc), 'w', encoding='utf-8') as f:
        f.write('\n'.join(dong) + '\n')
    return None


def giai_ma_path_agy(p):
    # ponytail: transcript.jsonl cua Antigravity luu tung gia tri args duoi dang chuoi JSON da boc ngoac kep
    if isinstance(p, str) and len(p) >= 2 and p[0] == '"' and p[-1] == '"':
        try:
            v = json.loads(p)
            if isinstance(v, str):
                return v
        except Exception:
            pass
    return p if isinstance(p, str) else None


def su_kien_ket(vao, goc, ch):
    phien = vao.get('session_id', '')[:8]
    tr_path = vao.get('transcript_path', '')
    if not phien or not tr_path or not os.path.isfile(tr_path):
        return None
    tin = lich_su(tr_path)
    tep, luot_nay = [], set()
    for d in dong_cuoi_tep(tr_path):
        if chu_nguoi_dung(d):
            luot_nay = set()
            continue
        if '"tool_use"' in d and any('"name":"%s"' % t in d for t in SUA_TEP):
            try:
                for x in json.loads(d)['message']['content']:
                    if x.get('type') == 'tool_use' and x.get('name') in SUA_TEP:
                        p = x.get('input', {}).get('file_path') or x.get('input', {}).get('notebook_path')
                        if p and p not in tep:
                            tep.append(p)
                        if p:
                            luot_nay.add(p)
            except Exception:
                pass
        elif '"FileChange"' in d and '"item_completed"' in d:
            try:
                it = json.loads(d)['payload']['item']
                for p in (it.get('changes') or {}) if it.get('type') == 'FileChange' and it.get('status') != 'failed' else ():
                    if p not in tep:
                        tep.append(p)
                    luot_nay.add(p)
            except Exception:
                pass
        elif '"tool_calls"' in d and any(t in d for t in SUA_TEP_AGY):
            try:
                for tc in json.loads(d).get('tool_calls') or []:
                    if tc.get('name') in SUA_TEP_AGY:
                        p = giai_ma_path_agy((tc.get('args') or {}).get('Path'))
                        if p and p not in tep:
                            tep.append(p)
                        if p:
                            luot_nay.add(p)
            except Exception:
                pass
    if not tin and not tep:
        return None
    thu_muc = goc + '/_doi/nhat-ky-phien'
    os.makedirs(thu_muc, exist_ok=True)
    cu = glob.glob('%s/*_%s.md' % (thu_muc, phien))
    ra = cu[0] if cu else '%s/%s_%s.md' % (thu_muc, gio(ch, '%Y-%m-%d'), phien)
    mo_dau = ''
    if cu:
        with open(ra, encoding='utf-8', errors='ignore') as f:
            m = re.search(r'^Mở đầu: (.*)$', f.read(), re.M)
        mo_dau = m.group(1) if m else ''
    if not mo_dau and tin:
        mo_dau = tin[0][1].replace('\n', ' ')[:200]
    dong = ['# Phiên %s (%s), máy tự ghi' % (phien, vao.get('cwd', goc)), 'Mở đầu: %s' % mo_dau,
            'Cập nhật: %s' % gio(ch, '%d/%m/%Y %H:%M'), '', '## 10 lượt cuối (tin người dùng → kết quả)']
    dong += ['- %s: %s\n  → %s' % (gio_iso(t, ch), c.replace('\n', ' ')[:300], (r or '(chưa trả lời)').replace('\n', ' ')[:200])
             for t, c, r in tin[-10:]]
    dong += ['', '## Tệp đã tạo hoặc sửa (%d)' % len(tep)] + ['- %s' % p for p in tep[-30:]]
    with open(ra, 'w', encoding='utf-8') as f:
        f.write('\n'.join(dong) + '\n')
    tep_dau = '%s/dau-tep_%s.json' % (thu_muc, phien)
    try:
        with open(tep_dau, encoding='utf-8') as f:
            dau = json.load(f)
    except Exception:
        dau = {}
    for p in tep:
        if p in luot_nay or p not in dau:
            dau[p] = bam(p)
    with open(tep_dau, 'w', encoding='utf-8') as f:
        json.dump(dau, f, ensure_ascii=False)
    return None


SU_KIEN = {'do': ('UserPromptSubmit', su_kien_do), 'nap': ('SessionStart', su_kien_nap),
           'truoc': ('PreCompact', su_kien_truoc), 'ket': ('Stop', su_kien_ket)}


def tim(tu, goc):
    """`phien.py tim "<tu>"`: tim trong nhat ky phien va tep ban giao (khong phan biet hoa thuong), in dong khop."""
    import unicodedata
    tu = unicodedata.normalize('NFC', tu).lower()
    kq = []
    for t in sorted(glob.glob(goc + '/_doi/nhat-ky-phien/*.md') + [t for n in noi_ban_giao(tim_cau_hinh({})[1]) for t in glob.glob(goc + n + '/ban-giao_*.md')], key=os.path.getmtime, reverse=True):
        with open(t, encoding='utf-8', errors='ignore') as f:
            for i, d in enumerate(f, 1):
                if tu in unicodedata.normalize('NFC', d).lower():
                    kq.append('%s:%d: %s' % (os.path.basename(t), i, d.strip()[:200]))
    return kq


def tu_kiem_agy():
    kho = os.path.expanduser('~/.claude/relaude/cua-so.json')  # su_kien_do hoc diem nen vao kho that: giu nguyen sau khi thu
    try:
        with open(kho, 'rb') as f:
            cu = f.read()
    except OSError:
        cu = None
    try:
        _tu_kiem_agy()
    finally:
        if cu is None:
            if os.path.exists(kho):
                os.remove(kho)
        else:
            with open(kho, 'wb') as f:
                f.write(cu)


def _tu_kiem_agy():
    import tempfile
    g = tempfile.mkdtemp().replace('\\', '/')
    tr = g + '/transcript.jsonl'
    tr_full = g + '/transcript_full.jsonl'
    bia = g + '/bia.md'
    with open(bia, 'w', encoding='utf-8') as f:
        f.write('v1')
    dong = [
        {'step_index': 0, 'source': 'USER_EXPLICIT', 'type': 'USER_INPUT', 'created_at': '2026-12-09T01:00:00Z',
         'content': '<USER_REQUEST>\nSửa nút tải <private>bí mật</private>\n</USER_REQUEST>\n<ADDITIONAL_METADATA>x</ADDITIONAL_METADATA>'},
        {'step_index': 1, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'model': 'gemini-4-hydrogen-medium',
         'input_tokens': 10_000, 'cache_read_tokens': 250_000,
         'tool_calls': [{'name': 'edit_file', 'args': {'Path': json.dumps(bia)}}]},
        {'step_index': 2, 'source': 'MODEL', 'type': 'PLANNER_RESPONSE', 'model': 'gemini-4-hydrogen-medium',
         'input_tokens': 1_000, 'cache_read_tokens': 260_000, 'content': 'Đã sửa xong nút tải.'},
    ]
    with open(tr, 'w', encoding='utf-8') as f:
        f.write('\n'.join(json.dumps(x, ensure_ascii=False, separators=(',', ':')) for x in dong) + '\n')
    raw = {'conversationId': 'efgh5678-0000', 'transcriptPath': tr, 'workspacePaths': [g], 'hookEventName': 'Stop'}
    vao, is_agy = chuan_hoa_vao(raw)
    assert is_agy and vao['session_id'] == 'efgh5678-0000'
    ch = dict(MAC_DINH, nguong=30)
    su_kien_ket(vao, g, ch)
    nk_path = glob.glob(g + '/_doi/nhat-ky-phien/*_efgh5678.md')[0]
    with open(nk_path, encoding='utf-8') as f:
        nk = f.read()
    assert 'Sửa nút tải' in nk and 'bí mật' not in nk and '→ Đã sửa xong nút tải.' in nk and bia in nk, nk
    ml = su_kien_nap({'source': 'startup', 'session_id': 'zzzz0000'}, g, ch, is_agy=True)
    assert 'efgh5678' in ml and 'phien.py" tim' in ml, ml
    r1 = su_kien_do(vao, g, ch, is_agy=True)  # 261k / 1M = 26% >= 25% -> nhac day du + dung khung ban giao
    assert r1 and 'SẮP TỰ NÉN' in r1 and glob.glob(g + '/ban-giao_*_efgh5678.md'), r1
    assert su_kien_do(vao, g, ch, is_agy=True) is None  # cung luot, chua compact -> khong spam
    # gia lap file bi sua ben ngoai + CHECKPOINT bi cat ngan
    with open(bia, 'w', encoding='utf-8') as f:
        f.write('v2 sua ngoai')
    cp_short = {'step_index': 3, 'source': 'SYSTEM', 'type': 'CHECKPOINT', 'created_at': '2026-12-09T02:00:00Z',
                'input_tokens': 5_000, 'cache_read_tokens': 500_000, 'content': 'short', 'truncated_fields': ['content']}
    cp_full = dict(cp_short, content='Tóm tắt đầy đủ <private>ẩn</private>', truncated_fields=[])
    with open(tr, 'a', encoding='utf-8') as f:
        f.write(json.dumps(cp_short, ensure_ascii=False, separators=(',', ':')) + '\n')
    with open(tr_full, 'w', encoding='utf-8') as f:
        f.write(json.dumps(cp_full, ensure_ascii=False, separators=(',', ':')) + '\n')
    r2 = su_kien_do(vao, g, ch, is_agy=True)
    assert r2 and 'đã đổi' in r2 and 'Vừa compact' in r2 and 'Bàn giao phiên efgh5678' in r2, r2
    tt_file = glob.glob(g + '/_doi/tom-tat-compact/tom-tat-compact_*_s3.md')[0]
    with open(tt_file, encoding='utf-8') as f:
        tt_txt = f.read()
    assert 'Tóm tắt đầy đủ' in tt_txt and 'ẩn' not in tt_txt, tt_txt
    # cung luot: token tang qua nguong thi van nhac (1 lan)
    tr2 = g + '/t2.jsonl'
    d2 = [dong[0], dict(dong[2], input_tokens=1_000, cache_read_tokens=50_000)]
    with open(tr2, 'w', encoding='utf-8') as f:
        f.write('\n'.join(json.dumps(x, ensure_ascii=False) for x in d2) + '\n')
    v2 = dict(vao, session_id='ijkl9012-0000', transcript_path=tr2)
    assert 'SẮP TỰ NÉN' not in (su_kien_do(v2, g, dict(ch), is_agy=True) or '')
    with open(tr2, 'a', encoding='utf-8') as f:
        f.write(json.dumps(dict(dong[2], input_tokens=1_000, cache_read_tokens=280_000)) + '\n')
    assert 'SẮP TỰ NÉN' in (su_kien_do(v2, g, dict(ch), is_agy=True) or '')
    assert su_kien_do(v2, g, dict(ch), is_agy=True) is None
    tr3 = g + '/t3.jsonl'
    with open(tr3, 'w', encoding='utf-8') as f:
        f.write(json.dumps(dong[0], ensure_ascii=False) + '\n')
    v3 = dict(vao, session_id='mnop3456-0000', transcript_path=tr3)
    r3 = su_kien_do(v3, g, dict(ch, dong_cuoi='day_du'), is_agy=True)
    assert r3 and 'chưa đo' in r3 and 'Kiến thức và skill' in r3, r3
    # hoc diem nen that tu CHECKPOINT: nguong = diem / 1M
    c = dict(MAC_DINH)
    tu_do(c, 100_000, ['{"type":"CHECKPOINT","model":"gemini-x","input_tokens":5000,"cache_read_tokens":510000}'], g + '/kho.json', is_agy=True)
    assert c['cua_so'] == 1_000_000 and c['nguong'] == 52, c
    c = dict(MAC_DINH)
    tu_do(c, 100_000, ['{"type":"PLANNER_RESPONSE","model":"gemini-x"}'], g + '/kho.json', is_agy=True)  # da hoc
    assert c['nguong'] == 52, c
    # kiem tra khong tao _doi/ khi khong co workspace
    assert tim_cau_hinh({'hookEventName': 'SessionStart'}, bat_buoc_goc=True)[0] is None
    shutil.rmtree(g)


def tu_kiem():
    """`phien.py tu-kiem`: chay kiem thu cho ca Claude Code va Antigravity tren du an gia."""
    import tempfile
    g = tempfile.mkdtemp().replace('\\', '/')
    tr = g + '/t.jsonl'
    dong = [{'type': 'user', 'timestamp': '2026-11-28T01:00:00', 'message': {'content': 'Làm bìa video <private>mật khẩu 123</private>'}},
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Write', 'input': {'file_path': g + '/bia.md'}}],
                                              'usage': {'input_tokens': 10, 'cache_read_input_tokens': 290_000}}},
            {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Xong bìa, lưu ở bia.png'}]}}]
    with open(g + '/bia.md', 'w', encoding='utf-8') as f:
        f.write('v1')
    with open(tr, 'w', encoding='utf-8') as f:
        f.write('\n'.join(json.dumps(x, ensure_ascii=False, separators=(',', ':')) for x in dong))
    ch, vao = dict(MAC_DINH, nguong=30, cua_so=1_000_000), {'session_id': 'abcd1234-x', 'transcript_path': tr, 'cwd': g}
    su_kien_ket(vao, g, ch)
    with open(glob.glob(g + '/_doi/nhat-ky-phien/*_abcd1234.md')[0], encoding='utf-8') as f:
        nk = f.read()
    assert 'Làm bìa video' in nk and 'mật khẩu' not in nk and '→ Xong bìa' in nk and g + '/bia.md' in nk, nk
    assert 'abcd1234' in su_kien_nap({'source': 'startup', 'session_id': 'zzzz'}, g, ch)
    assert su_kien_nap({'source': 'startup', 'session_id': 'abcd1234'}, g, ch) is None
    r = su_kien_do(vao, g, ch)
    assert 'SẮP TỰ NÉN' in r and glob.glob(g + '/ban-giao_*_abcd1234.md'), r
    ch['nguong'] = 90
    assert su_kien_do(vao, g, ch).startswith('[relaude] Context:')
    assert tim('BÌA', g)
    su_kien_truoc(vao, g, ch)
    nap = su_kien_nap({'source': 'compact', 'session_id': 'abcd1234'}, g, ch)
    assert 'abcd1234' in nap and 'đã đổi' not in nap and 'Bẫy đã gặp' in nap, nap
    with open(g + '/bia.md', 'w', encoding='utf-8') as f:
        f.write('v2 luong khac sua')
    assert 'đã đổi' in su_kien_nap({'source': 'compact', 'session_id': 'abcd1234'}, g, ch)
    with open(tr, 'a', encoding='utf-8') as f:
        f.write('\n' + json.dumps({'type': 'user', 'message': {'content': 'việc khác'}}, ensure_ascii=False, separators=(',', ':')))
    su_kien_ket(vao, g, ch)
    assert 'đã đổi' in su_kien_nap({'source': 'compact', 'session_id': 'abcd1234'}, g, ch)
    # thu_muc_ban_giao: ghi moi vao thu muc rieng, ban giao cu o goc van nap duoc
    cb = dict(ch, thu_muc_ban_giao='_doi/ban-giao')
    for t in glob.glob(g + '/ban-giao_*_abcd1234.md'):
        os.remove(t)
    with open(g + '/ban-giao_01-01_abcd1234.md', 'w', encoding='utf-8') as f:
        f.write('# viết tay ở gốc')
    assert 'viết tay ở gốc' in su_kien_nap({'source': 'compact', 'session_id': 'abcd1234'}, g, cb)
    os.remove(g + '/ban-giao_01-01_abcd1234.md')
    assert '/_doi/ban-giao/ban-giao_' in khung_ban_giao(vao, g, cb, 'abcd1234').replace('\\', '/')
    # nap_theo_tu_khoa
    with open(g + '/thamchieu.md', 'w', encoding='utf-8') as f:
        f.write('x <!-- a -->Giá phòng 500k<!-- /a --> y')
    ck = dict(ch, nap_theo_tu_khoa=[{'tu_khoa': ['giá phòng'], 'tep': 'thamchieu.md', 'dau': '<!-- a -->', 'cuoi': '<!-- /a -->', 'loi': '[Bảng giá]'}])
    assert '[Bảng giá]\nGiá phòng 500k' in su_kien_do(dict(vao, prompt='Cho hỏi GIÁ PHÒNG'), g, ck)
    assert 'Giá phòng 500k' not in su_kien_do(dict(vao, prompt='làm bìa video'), g, ck)
    assert 'Giá phòng 500k' not in su_kien_do(dict(vao, prompt='giá phòng'), g, ch)  # khong khai thi khong nap
    cu = os.environ.pop('CLAUDE_AUTOCOMPACT_PCT_OVERRIDE', None)
    kho = g + '/kho/cua-so.json'
    for t, cs, nhac in ((100_000, 200_000, False), (155_000, 200_000, True), (290_000, 1_000_000, False), (760_000, 1_000_000, True)):
        c = dict(MAC_DINH)
        tu_do(c, t, (), kho)
        assert c['cua_so'] == cs and (t * 100 / cs >= c['nguong'] - 5) == nhac, (t, c)
    c = dict(MAC_DINH)
    tu_do(c, 40_000, ['"model":"claude-x"', '"trigger":"auto","preTokens":801000'], kho)
    assert c['cua_so'] == 1_000_000
    c = dict(MAC_DINH)
    tu_do(c, 155_000, ['"model":"claude-x"'], kho)
    assert c['cua_so'] == 1_000_000, c
    if cu:
        os.environ['CLAUDE_AUTOCOMPACT_PCT_OVERRIDE'] = cu
    shutil.rmtree(g)
    tu_kiem_agy()
    tu_kiem_codex()
    print('tu-kiem: dat (Claude Code + Codex + Antigravity)')


def tu_kiem_codex():
    """Rollout Codex: tin nguoi dung, tra loi, tep sua (FileChange), token va cua so tu token_count."""
    import tempfile
    g = tempfile.mkdtemp().replace('\\', '/')
    tr = g + '/rollout.jsonl'

    def ev(item):
        return {'type': 'event_msg', 'timestamp': '2026-12-11T01:00:00Z', 'payload': {'type': 'item_completed', 'item': item}}
    dong = [ev({'type': 'UserMessage', 'content': [{'type': 'text', 'text': '# AGENTS.md instructions'}]}),
            ev({'type': 'UserMessage', 'content': [{'type': 'text', 'text': 'Sửa trang chủ <private>khóa</private>'}]}),
            ev({'type': 'FileChange', 'changes': {g + '/trang.html': {'type': 'add', 'content': 'x'}}}),
            ev({'type': 'AgentMessage', 'content': [{'type': 'Text', 'text': 'Đã sửa trang chủ.'}]}),
            {'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {
                'last_token_usage': {'input_tokens': 400_000, 'cached_input_tokens': 390_000}, 'model_context_window': 800_000}}}]
    with open(g + '/trang.html', 'w', encoding='utf-8') as f:
        f.write('x')
    with open(tr, 'w', encoding='utf-8') as f:
        f.write('\n'.join(json.dumps(x, ensure_ascii=False, separators=(',', ':')) for x in dong) + '\n')
    vao = {'session_id': 'c0dex123-x', 'transcript_path': tr, 'cwd': g, 'hook_event_name': 'Stop'}
    assert not chuan_hoa_vao(vao)[1]
    assert chuan_hoa_vao({'session_id': '01a26127-73e2-75e3-89a2-8f819ecec938', 'transcript_path': 'x/rollout-1.jsonl'})[0]['session_id'] == '19ecec938'[-8:]
    assert do_token(dong_cuoi_tep(tr)) == 400_000
    ch = dict(MAC_DINH)
    su_kien_ket(vao, g, ch)
    with open(glob.glob(g + '/_doi/nhat-ky-phien/*_c0dex123.md')[0], encoding='utf-8') as f:
        nk = f.read()
    assert 'Sửa trang chủ' in nk and 'khóa' not in nk and 'AGENTS.md' not in nk and '→ Đã sửa trang chủ.' in nk and g + '/trang.html' in nk, nk
    c = dict(MAC_DINH)
    tu_do(c, 400_000, dong_cuoi_tep(tr))
    assert c['cua_so'] == 800_000 and 1 <= c['nguong'] <= 100, c
    r = su_kien_do(dict(vao, prompt='tiếp'), g, dict(MAC_DINH, nguong=50))  # 50% >= 50-5: nhac ban giao
    assert 'SẮP TỰ NÉN' in r, r
    shutil.rmtree(g)


def main():
    su_kien = sys.argv[1] if len(sys.argv) > 1 else ''
    if su_kien == 'tu-kiem':
        return tu_kiem()
    if su_kien == 'tim':
        sys.stdout.reconfigure(encoding='utf-8')
        goc = tim_cau_hinh({})[0]
        print('\n'.join(tim(' '.join(sys.argv[2:]), goc)) or 'Không thấy.')
        return
    vao_tho = doc_vao()
    vao, is_agy = chuan_hoa_vao(vao_tho)
    goc, ch = tim_cau_hinh(vao, bat_buoc_goc=is_agy)
    if su_kien not in SU_KIEN or not goc or ch.get('tat') or vao.get('agent_id'):  # Codex: agent con dung chung session_id cha
        if is_agy and su_kien == 'ket':
            sys.stdout.buffer.write(b'{"decision":"stop"}\n')
        return
    try:
        fn = SU_KIEN[su_kien][1]
        ra = fn(vao, goc, ch, is_agy=is_agy) if su_kien in ('do', 'nap') else fn(vao, goc, ch)
    except Exception as e:  # hook loi khong duoc chan phien
        ra = '[relaude] Lỗi %s: %s' % (su_kien, e) if su_kien in ('do', 'nap') else None
    if is_agy:
        if su_kien == 'ket':
            sys.stdout.buffer.write(b'{"decision":"stop"}\n')
        elif ra and su_kien in ('do', 'nap'):
            payload = {'injectSteps': [{'systemMessage': {'systemMessage': ra}}]}
            sys.stdout.buffer.write((json.dumps(payload, ensure_ascii=False) + '\n').encode('utf-8'))
    elif ra and su_kien in ('do', 'nap'):
        payload = {'hookSpecificOutput': {'hookEventName': SU_KIEN[su_kien][0], 'additionalContext': ra}}
        sys.stdout.buffer.write(json.dumps(payload).encode('utf-8'))


if __name__ == '__main__':
    main()
