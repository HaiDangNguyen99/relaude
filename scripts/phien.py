"""relaude: bo nho giua cac phien Claude Code, khong goi AI.

Su kien (khai trong hooks/hooks.json):
  UserPromptSubmit -> do     do context, nhac viet ban giao khi gan nguong compact, luu ban tom tat compact
  PreCompact       -> truoc  chup 5 tin gan nhat cua nguoi dung, chep ban giao
  SessionStart     -> nap    startup: muc luc N phien gan nhat; compact/clear: nap ban giao + anh chup cua dung phien
  Stop             -> ket    ghi de nhat ky phien _doi/nhat-ky-phien/<ngay>_<ma8>.md

Cau hinh tuy chon: <du an>/.claude/phien.json (xem README). Khong co tep thi dung mac dinh, goc = thu muc du an.
"""
import calendar, glob, hashlib, json, os, re, shutil, sys, time, unicodedata

# nguong, cua_so = 0: tu do (xem tu_do)
MAC_DINH = {'nguong': 0, 'cua_so': 0, 'mui_gio': 7, 'so_phien': 5, 'nhac_do_truoc': False,
            'dong_cuoi': 'context', 'tim_them': [], 'tat': False, 'nhac_lai': 10,
            'thu_muc_ban_giao': '', 'nap_theo_tu_khoa': []}
CAU_HINH_CHUNG = os.path.expanduser('~/.claude/relaude/cau-hinh.json')  # cau hinh chung tren may, phien.json du an de len
DUOI = 4_000_000  # chi doc 4 MB cuoi transcript
SUA_TEP = ('Write', 'Edit', 'MultiEdit', 'NotebookEdit')


def doc_vao():
    try:
        return json.loads(sys.stdin.buffer.read().decode('utf-8', 'ignore'))  # Windows: stdin cp1252 lam hong chu Viet
    except Exception:
        return {}


def mac_dinh():
    """MAC_DINH + cau hinh chung tren may (~/.claude/relaude/cau-hinh.json, neu co)."""
    try:
        return {**MAC_DINH, **json.load(open(CAU_HINH_CHUNG, encoding='utf-8'))}
    except Exception:
        return dict(MAC_DINH)


def tim_cau_hinh(vao):
    """(goc, cau_hinh): thu muc gan nhat co .claude/phien.json, khong co thi thu muc du an."""
    bat_dau = os.path.abspath(os.environ.get('CLAUDE_PROJECT_DIR') or vao.get('cwd') or os.getcwd())
    d = bat_dau
    while True:
        tep = os.path.join(d, '.claude', 'phien.json')
        if os.path.isfile(tep):
            try:
                ch = json.load(open(tep, encoding='utf-8'))
            except Exception:
                ch = {}
            return d.replace('\\', '/'), {**mac_dinh(), **ch}
        cha = os.path.dirname(d)
        if cha == d:
            return bat_dau.replace('\\', '/'), mac_dinh()
        d = cha


def dong_cuoi_tep(duong_dan):
    with open(duong_dan, 'rb') as f:
        f.seek(0, os.SEEK_END); n = f.tell(); f.seek(max(0, n - DUOI))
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
        return hashlib.sha1(open(p, 'rb').read()).hexdigest()[:12]
    except OSError:
        return None


def tep_da_doi(goc, phien):
    """Tep phien nay da sua (Write/Edit) ma noi dung khac lan cuoi phien nay sua: luong khac hoac lenh shell da doi."""
    try:
        dau = json.load(open('%s/_doi/nhat-ky-phien/dau-tep_%s.json' % (goc, phien), encoding='utf-8'))
    except Exception:
        return []
    return [p for p, h in dau.items() if h != bam(p)]


def so(t):
    return format(t, ',').replace(',', '.')


def do_token(dong):
    for d in reversed(dong):
        if '"usage"' not in d or '"isSidechain":true' in d:
            continue
        try:
            u = json.loads(d)['message']['usage']
        except Exception:
            continue
        return u.get('input_tokens', 0) + u.get('cache_creation_input_tokens', 0) + u.get('cache_read_input_tokens', 0)
    return None


def chu_nguoi_dung(d):
    """Dong transcript -> (timestamp, chu nguoi dung go) hoac None (tool_result, tin he thong, tom tat compact)."""
    if '"type":"user"' not in d or '"toolUseResult"' in d or '"isCompactSummary":true' in d or '"isMeta":true' in d:
        return None
    try:
        o = json.loads(d)
    except Exception:
        return None
    c = o.get('message', {}).get('content')
    if isinstance(c, list):
        c = '\n'.join(x.get('text', '') for x in c if isinstance(x, dict) and x.get('type') == 'text')
    if not isinstance(c, str) or not c.strip():
        return None
    m = re.findall(r'<message[^>]*from="human"[^>]*>(.*?)</message>', c, re.S)  # tin qua Remote Control/project
    if m:
        c = '\n'.join(m)
    elif c.lstrip().startswith('<'):
        return None
    return o.get('timestamp', ''), bo_rieng_tu(c.strip())[:1500]


def chu_tra_loi(d):
    """Dong assistant -> chu tra loi (text, hoac tin gui qua cong cu *post_message/*reply), khong co thi None."""
    if '"type":"assistant"' not in d:
        return None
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


def lich_su(duong_dan):
    """[(timestamp, tin nguoi dung, cau tra loi cuoi cua luot do)] - kieu observation cua claude-mem nhung khong goi AI."""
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
                if phien in os.path.basename(t) or phien in open(t, encoding='utf-8', errors='ignore').read(400):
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
    tin, ra = unicodedata.normalize('NFC', tin).lower(), ''
    for m in ch['nap_theo_tu_khoa']:
        if not any(unicodedata.normalize('NFC', k).lower() in tin for k in m.get('tu_khoa', [])):
            continue
        tep = m.get('tep', '')
        tep = tep if os.path.isabs(tep) else '%s/%s' % (goc, tep)
        try:
            nd = open(tep, encoding='utf-8').read()
            if m.get('dau'):
                nd = nd.split(m['dau'])[1].split(m.get('cuoi') or m['dau'])[0]
        except (OSError, IndexError):
            ra += '\n[relaude] Không đọc được tệp tham chiếu %s.' % tep
            continue
        ra += '\n%s\n%s' % (m.get('loi', '[relaude] Tệp tham chiếu %s:' % tep), nd.strip()[:20000])
    return ra


def luu_tom_tat(dong, goc):
    """Luu ban tom tat compact moi nhat (moi ban mot lan)."""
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
    open(ra, 'w', encoding='utf-8').write(c)
    return ra


def dem_luot(goc, phien):
    """So luot nguoi dung da go trong phien (luu o _doi/relaude-trang-thai.json, giu 50 phien gan nhat)."""
    tep = goc + '/_doi/relaude-trang-thai.json'
    try:
        tt = json.load(open(tep, encoding='utf-8'))
    except Exception:
        tt = {}
    tt[phien] = tt.pop(phien, 0) + 1  # pop + gan lai: phien vua dung nam cuoi dict
    os.makedirs(goc + '/_doi', exist_ok=True)
    json.dump(dict(list(tt.items())[-50:]), open(tep, 'w', encoding='utf-8'))
    return tt[phien]


def khung_ban_giao(vao, goc, ch, phien):
    """Hoc tu claude-mem: may tu dung khung ban giao tu nhat ky (tin + ket qua + tep), Claude chi dien phan can suy nghi."""
    co = ban_giao_cua_phien(goc, ch, phien)
    if co:
        return co[0]
    thu_muc = goc + noi_ban_giao(ch)[0]
    os.makedirs(thu_muc, exist_ok=True)
    ra = '%s/ban-giao_%s_%s.md' % (thu_muc, gio(ch, '%d-%m'), phien)
    try:
        su_kien_ket(vao, goc, ch)  # cap nhat nhat ky truoc
        nk = open(glob.glob('%s/_doi/nhat-ky-phien/*_%s.md' % (goc, phien))[0], encoding='utf-8').read()
    except Exception:
        nk = ''
    open(ra, 'w', encoding='utf-8').write(
        '# Bàn giao phiên %s, %s\n\n## Đang làm\n(điền: việc đang dở, câu người dùng vừa giao)\n\n## Đã chốt\n(điền)\n\n'
        '## Bước tiếp\n(điền)\n\n## Bẫy đã gặp\n(tùy chọn, 1-2 dòng: cách đã thử, vì sao hỏng, khi nào đáng thử lại; trống thì xóa mục này)\n\n## Cấu hình dễ nhầm\n(điền: cổng, đường dẫn, lệnh hay sai)\n\n## Máy tự chép từ nhật ký (xóa dòng không cần)\n%s\n'
        % (phien, gio(ch, '%d/%m/%Y %H:%M'), nk.split('\n', 3)[-1][:6000]))
    return ra


def tu_do(ch, t, dong=(), kho=None):
    """Khong khai nguong: theo CLAUDE_AUTOCOMPACT_PCT_OVERRIDE, khong co thi 80. Khong khai cua_so: lay cua so da hoc
    tu lan may tu nen that cua model do; chua hoc thi thu 200k truoc, qua diem nen ma chua nen thi la 1 trieu."""
    kho = kho or os.path.expanduser('~/.claude/relaude/cua-so.json')
    try:
        ch['nguong'] = ch['nguong'] or int(os.environ.get('CLAUDE_AUTOCOMPACT_PCT_OVERRIDE') or 80)
    except ValueError:
        ch['nguong'] = 80
    if ch['cua_so']:
        return
    try:
        hoc = json.load(open(kho, encoding='utf-8'))
    except Exception:
        hoc = {}
    model = ([m for d in dong for m in re.findall(r'"model":"(claude-[^"]+)"', d[:2000])] or ['?'])[-1]
    nen = [int(n) for d in dong for n in re.findall(r'"trigger":"auto","preTokens":(\d+)', d)]
    diem = 200_000 * ch['nguong'] / 100
    if nen:
        moi = 1_000_000 if nen[-1] > diem + 20_000 else 200_000
        if hoc.get(model) != moi:
            hoc[model] = moi
            os.makedirs(os.path.dirname(kho), exist_ok=True)
            json.dump(hoc, open(kho, 'w', encoding='utf-8'))
    ch['cua_so'] = hoc.get(model) or (200_000 if t <= diem else 1_000_000)


def su_kien_do(vao, goc, ch):
    phien = vao.get('session_id', '')[:8]
    try:
        dong = dong_cuoi_tep(vao['transcript_path'])
    except Exception:
        dong = []
    t, loi = do_token(dong), ''
    luot = dem_luot(goc, phien)
    try:
        ra = luu_tom_tat(dong, goc)
    except Exception:
        ra = None
    # Hoc tu rtk: lap lai luat moi luot la token thua. Nhac day du o luot 1, moi ch['nhac_lai'] luot, ngay sau compact, va khi sap nen.
    if t is not None:
        tu_do(ch, t, dong)
        p = t * 100 / ch['cua_so']
        sap_nen = p >= ch['nguong'] - 5
        day_du = luot % ch['nhac_lai'] == 1 or ra or sap_nen
        if not day_du:
            loi = 'Context: %s token, %.0f%%%s.' % (so(t), p, '' if ch['dong_cuoi'] == 'tat' else ' (ghi cuối câu trả lời như đã dặn)')
            return '[relaude] ' + loi + nap_theo_tu_khoa(vao.get('prompt', ''), goc, ch)
        loi = 'Context phiên này: %.0f%% (%s / %s token), ngưỡng compact %d%%.' % (p, so(t), so(ch['cua_so']), ch['nguong'])
        if ch['dong_cuoi'] == 'context':
            loi += ' Ghi dòng "Context: %s token, %.0f%%" ở cuối mọi câu trả lời.' % (so(t), p)
        elif ch['dong_cuoi'] == 'day_du':
            loi += (' Cuối mọi câu trả lời ghi hai dòng: "Kiến thức và skill đã áp dụng: ..." rồi "Context luồng này: %s token, %.0f%%".'
                    % (so(t), p))
        if sap_nen:
            bg = khung_ban_giao(vao, goc, ch, phien)
            loi += (' SẮP TỰ NÉN: ngay lượt này hoàn thiện tệp bàn giao %s (máy đã viết sẵn khung từ nhật ký; điền các mục "(điền)", '
                    'xóa dòng thừa, dưới 60 dòng). Sau khi nén, hook nạp lại đúng tệp này.' % bg)
    if ra:
        loi += ' Vừa compact: bản tóm tắt lưu ở %s.' % ra
    if ch['nhac_do_truoc']:
        loi = ('Trước khi trả lời về số liệu, nguyên nhân, trạng thái: chạy lệnh đo hoặc mở tệp trước; chưa đo được thì nói "chưa đo". '
               + loi)
    loi += nap_theo_tu_khoa(vao.get('prompt', ''), goc, ch)
    return ('[relaude] ' + loi) if loi else None


def muc_luc(goc, ch, phien):
    thu_muc = goc + '/_doi/nhat-ky-phien'
    tep = [t for t in sorted(glob.glob(thu_muc + '/*.md'), key=os.path.getmtime, reverse=True) if phien not in t][:ch['so_phien']]
    if not tep:
        return None
    dong = []
    for t in tep:
        s = open(t, encoding='utf-8', errors='ignore').read()
        m = re.search(r'^Mở đầu: (.*)$', s, re.M)
        k = re.search(r'## Tệp đã tạo hoặc sửa \((\d+)\)', s)
        dong.append('- %s | %s | %s tệp sửa | %s' % (gio(ch, epoch=os.path.getmtime(t)), (m.group(1) if m else '')[:120],
                                                    k.group(1) if k else 0, os.path.basename(t)))
    return ('[relaude] %d phiên gần nhất ở dự án này (mới nhất trước). Chỉ mở tệp trong %s khi việc mới liên quan; '
            'tìm việc cũ: grep -ri "<từ khóa>" "%s":\n%s' % (len(dong), thu_muc, thu_muc, '\n'.join(dong)))


def su_kien_nap(vao, goc, ch):
    nguon, phien = vao.get('source', ''), vao.get('session_id', '')[:8]
    if nguon == 'startup':
        return muc_luc(goc, ch, phien or '-')
    if nguon not in ('clear', 'compact'):
        return None
    loi = ''
    doi = tep_da_doi(goc, phien)
    if doi:
        loi += ('[relaude] Các tệp này đã đổi sau lần cuối phiên này sửa (luồng khác hoặc lệnh shell). Đọc lại trước khi làm theo '
                '"Bước tiếp" trong bàn giao:\n%s\n\n' % '\n'.join('- ' + p for p in doi))
    chup = tep_cua_phien([goc + '/_doi/tom-tat-compact'], 'truoc-compact_*.md', phien)
    if chup:
        loi += '[relaude] Ảnh chụp ngay trước lần %s này, %s:\n\n%s\n\n' % (nguon, chup[0], open(chup[0], encoding='utf-8').read()[:8000])
    bg = ban_giao_cua_phien(goc, ch, phien)
    if bg:
        loi += ('[relaude] Context vừa được làm sạch (%s). Làm tiếp theo tệp bàn giao của phiên này %s, không hỏi lại những gì tệp đã ghi:\n\n%s'
                % (nguon, bg[0], open(bg[0], encoding='utf-8').read()[:20000]))
    return loi or None


def su_kien_truoc(vao, goc, ch):
    thu_muc = goc + '/_doi/tom-tat-compact'
    os.makedirs(thu_muc, exist_ok=True)
    luc, phien = gio(ch, '%Y%m%d-%H%M'), vao.get('session_id', 'khong-ro')[:8]
    su_kien_ket(vao, goc, ch)  # nen giua luot: Stop chua chay, ghi dau tep cua luot nay truoc
    bg = [khung_ban_giao(vao, goc, ch, phien)]  # chua kip nhac (nen som, /compact tay) thi may tu tao khung tu nhat ky
    if bg:
        shutil.copy2(bg[0], '%s/ban-giao_truoc-compact_%s_%s.md' % (thu_muc, phien, luc))
    dong = ['# Ảnh chụp trước compact %s (phiên %s, máy tự ghi)' % (luc, phien), '', '## 5 tin gần nhất của người dùng']
    dong += ['- %s: %s' % (gio_iso(t, ch), c) for t, c in tin_nguoi_dung(vao['transcript_path'])]
    open('%s/truoc-compact_%s_%s.md' % (thu_muc, phien, luc), 'w', encoding='utf-8').write('\n'.join(dong) + '\n')
    return None


def su_kien_ket(vao, goc, ch):
    phien = vao.get('session_id', '')[:8]
    if not phien:
        return None
    tin = lich_su(vao['transcript_path'])
    tep, luot_nay = [], set()
    for d in dong_cuoi_tep(vao['transcript_path']):
        if chu_nguoi_dung(d):
            luot_nay = set()
            continue
        if '"tool_use"' not in d or not any('"name":"%s"' % t in d for t in SUA_TEP):
            continue
        try:
            for x in json.loads(d)['message']['content']:
                if x.get('type') == 'tool_use' and x.get('name') in SUA_TEP:
                    p = x.get('input', {}).get('file_path') or x.get('input', {}).get('notebook_path')
                    if p and p not in tep:
                        tep.append(p)
                    luot_nay.add(p)
        except Exception:
            pass
    thu_muc = goc + '/_doi/nhat-ky-phien'
    os.makedirs(thu_muc, exist_ok=True)
    cu = glob.glob('%s/*_%s.md' % (thu_muc, phien))
    ra = cu[0] if cu else '%s/%s_%s.md' % (thu_muc, gio(ch, '%Y-%m-%d'), phien)
    mo_dau = ''
    if cu:  # giu tin mo dau da ghi (transcript dai chi doc duoc phan cuoi)
        m = re.search(r'^Mở đầu: (.*)$', open(ra, encoding='utf-8').read(), re.M)
        mo_dau = m.group(1) if m else ''
    if not mo_dau and tin:
        mo_dau = tin[0][1].replace('\n', ' ')[:200]
    dong = ['# Phiên %s (%s), máy tự ghi' % (phien, vao.get('cwd', goc)), 'Mở đầu: %s' % mo_dau,
            'Cập nhật: %s' % gio(ch, '%d/%m/%Y %H:%M'), '', '## 10 lượt cuối (tin người dùng → kết quả)']
    dong += ['- %s: %s\n  → %s' % (gio_iso(t, ch), c.replace('\n', ' ')[:300], (r or '(chưa trả lời)').replace('\n', ' ')[:200])
             for t, c, r in tin[-10:]]
    dong += ['', '## Tệp đã tạo hoặc sửa (%d)' % len(tep)] + ['- %s' % p for p in tep[-30:]]
    open(ra, 'w', encoding='utf-8').write('\n'.join(dong) + '\n')
    # dau tep: chi cap nhat tep phien sua trong luot nay; tep cu giu dau cu de luc nap lai biet ai khac da doi
    tep_dau = '%s/dau-tep_%s.json' % (thu_muc, phien)
    try:
        dau = json.load(open(tep_dau, encoding='utf-8'))
    except Exception:
        dau = {}
    for p in tep:
        if p in luot_nay or p not in dau:
            dau[p] = bam(p)
    json.dump(dau, open(tep_dau, 'w', encoding='utf-8'), ensure_ascii=False)
    return None


SU_KIEN = {'do': ('UserPromptSubmit', su_kien_do), 'nap': ('SessionStart', su_kien_nap),
           'truoc': ('PreCompact', su_kien_truoc), 'ket': ('Stop', su_kien_ket)}


def tim(tu, goc):
    """`phien.py tim "<tu>"`: tim trong nhat ky phien va tep ban giao (khong phan biet hoa thuong), in dong khop."""
    import unicodedata
    tu = unicodedata.normalize('NFC', tu).lower()
    kq = []
    for t in sorted(glob.glob(goc + '/_doi/nhat-ky-phien/*.md') + [t for n in noi_ban_giao(tim_cau_hinh({})[1]) for t in glob.glob(goc + n + '/ban-giao_*.md')], key=os.path.getmtime, reverse=True):
        for i, d in enumerate(open(t, encoding='utf-8', errors='ignore'), 1):
            if tu in unicodedata.normalize('NFC', d).lower():
                kq.append('%s:%d: %s' % (os.path.basename(t), i, d.strip()[:200]))
    return kq


def tu_kiem():
    """`phien.py tu-kiem`: chay 4 su kien tren du an gia, assert ket qua."""
    import tempfile
    g = tempfile.mkdtemp().replace('\\', '/')
    tr = g + '/t.jsonl'
    dong = [{'type': 'user', 'timestamp': '2026-11-28T01:00:00', 'message': {'content': 'Làm bìa video <private>mật khẩu 123</private>'}},
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Write', 'input': {'file_path': g + '/bia.md'}}],
                                              'usage': {'input_tokens': 10, 'cache_read_input_tokens': 290_000}}},
            {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Xong bìa, lưu ở bia.png'}]}}]
    open(g + '/bia.md', 'w', encoding='utf-8').write('v1')
    open(tr, 'w', encoding='utf-8').write('\n'.join(json.dumps(x, ensure_ascii=False, separators=(',', ':')) for x in dong))
    ch, vao = dict(MAC_DINH, nguong=30, cua_so=1_000_000), {'session_id': 'abcd1234-x', 'transcript_path': tr, 'cwd': g}
    su_kien_ket(vao, g, ch)
    nk = open(glob.glob(g + '/_doi/nhat-ky-phien/*_abcd1234.md')[0], encoding='utf-8').read()
    assert 'Làm bìa video' in nk and 'mật khẩu' not in nk and '→ Xong bìa' in nk and g + '/bia.md' in nk, nk
    assert 'abcd1234' in su_kien_nap({'source': 'startup', 'session_id': 'zzzz'}, g, ch)
    assert su_kien_nap({'source': 'startup', 'session_id': 'abcd1234'}, g, ch) is None  # khong tu nap chinh minh
    r = su_kien_do(vao, g, ch)  # 29% >= 30-5: phai nhac day du va dung khung ban giao
    assert 'SẮP TỰ NÉN' in r and glob.glob(g + '/ban-giao_*_abcd1234.md'), r  # mac dinh: goc du an
    ch['nguong'] = 90
    assert su_kien_do(vao, g, ch).startswith('[relaude] Context:')  # luot 2: dong ngan
    assert tim('BÌA', g)
    su_kien_truoc(vao, g, ch)
    nap = su_kien_nap({'source': 'compact', 'session_id': 'abcd1234'}, g, ch)
    assert 'abcd1234' in nap and 'đã đổi' not in nap and 'Bẫy đã gặp' in nap, nap
    open(g + '/bia.md', 'w', encoding='utf-8').write('v2 luong khac sua')
    assert 'đã đổi' in su_kien_nap({'source': 'compact', 'session_id': 'abcd1234'}, g, ch)
    open(tr, 'a', encoding='utf-8').write('\n' + json.dumps({'type': 'user', 'message': {'content': 'việc khác'}}, ensure_ascii=False, separators=(',', ':')))
    su_kien_ket(vao, g, ch)  # luot sau khong sua bia.md: dau cu giu nguyen, van bao doi
    assert 'đã đổi' in su_kien_nap({'source': 'compact', 'session_id': 'abcd1234'}, g, ch)
    # thu_muc_ban_giao: ghi moi vao thu muc rieng, ban giao cu o goc van nap duoc
    cb = dict(ch, thu_muc_ban_giao='_doi/ban-giao')
    open(g + '/ban-giao_01-01_abcd1234.md', 'w', encoding='utf-8').write('# viết tay ở gốc')
    for t in glob.glob(g + '/ban-giao_*_abcd1234.md'):
        if 'viết tay' not in open(t, encoding='utf-8').read():
            os.remove(t)
    assert 'viết tay ở gốc' in su_kien_nap({'source': 'compact', 'session_id': 'abcd1234'}, g, cb)
    os.remove(g + '/ban-giao_01-01_abcd1234.md')
    assert '/_doi/ban-giao/ban-giao_' in khung_ban_giao(vao, g, cb, 'abcd1234').replace('\\', '/')
    # nap_theo_tu_khoa
    open(g + '/thamchieu.md', 'w', encoding='utf-8').write('x <!-- a -->Giá phòng 500k<!-- /a --> y')
    ck = dict(ch, nap_theo_tu_khoa=[{'tu_khoa': ['giá phòng'], 'tep': 'thamchieu.md', 'dau': '<!-- a -->', 'cuoi': '<!-- /a -->', 'loi': '[Bảng giá]'}])
    assert '[Bảng giá]\nGiá phòng 500k' in su_kien_do(dict(vao, prompt='Cho hỏi GIÁ PHÒNG'), g, ck)
    assert 'Giá phòng 500k' not in su_kien_do(dict(vao, prompt='làm bìa video'), g, ck)
    assert 'Giá phòng 500k' not in su_kien_do(dict(vao, prompt='giá phòng'), g, ch)  # khong khai thi khong nap
    cu = os.environ.pop('CLAUDE_AUTOCOMPACT_PCT_OVERRIDE', None)
    kho = g + '/kho/cua-so.json'
    for t, cs, nhac in ((100_000, 200_000, False), (155_000, 200_000, True), (290_000, 1_000_000, False), (760_000, 1_000_000, True)):
        c = dict(MAC_DINH); tu_do(c, t, (), kho)
        assert c['cua_so'] == cs and (t * 100 / cs >= c['nguong'] - 5) == nhac, (t, c)
    c = dict(MAC_DINH); tu_do(c, 40_000, ['"model":"claude-x"', '"trigger":"auto","preTokens":801000'], kho)
    assert c['cua_so'] == 1_000_000
    c = dict(MAC_DINH); tu_do(c, 155_000, ['"model":"claude-x"'], kho)  # da hoc: khong nhac som nua
    assert c['cua_so'] == 1_000_000, c
    if cu:
        os.environ['CLAUDE_AUTOCOMPACT_PCT_OVERRIDE'] = cu
    shutil.rmtree(g)
    print('tu-kiem: dat')


def main():
    su_kien = sys.argv[1] if len(sys.argv) > 1 else ''
    if su_kien == 'tu-kiem':
        return tu_kiem()
    if su_kien == 'tim':
        sys.stdout.reconfigure(encoding='utf-8')
        goc = tim_cau_hinh({})[0]
        print('\n'.join(tim(' '.join(sys.argv[2:]), goc)) or 'Không thấy.')
        return
    vao = doc_vao()
    goc, ch = tim_cau_hinh(vao)
    if su_kien not in SU_KIEN or ch.get('tat'):
        return
    try:
        ra = SU_KIEN[su_kien][1](vao, goc, ch)
    except Exception as e:  # hook loi khong duoc chan phien
        ra = '[relaude] Lỗi %s: %s' % (su_kien, e) if su_kien in ('do', 'nap') else None
    if ra and su_kien in ('do', 'nap'):
        sys.stdout.buffer.write(json.dumps({'hookSpecificOutput': {'hookEventName': SU_KIEN[su_kien][0], 'additionalContext': ra}}).encode('utf-8'))


if __name__ == '__main__':
    main()
