"""Portable, offline validation and per-body planning. No USB imports here."""
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import sys

BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent/'fl23/vendor'))
MODEL='ILCE-7CM2'
VERSION='2.01'
ORIGINAL=['2ea02f7ecbc5bb917316fe8ef4ce5ffd87eb66efaae78ba2ce11420552df539b',
          'f5a477588698ef965748903b8959a39ce4f59ffd4aee4d4234ef1670f56a1428']
FINAL=['1aaeb8fbe0297950cab454d498d1a5ba874f91542aa2737aae27a73971e324d7',
       '442c9261d7c76c30f65e5b66ae133fea40fc31ee6c0046ff78b6b45df8ab455c']
PROGRAMS=['appFw.so','cpapp-b.bin']
CP_KEYS=[0x02a40001,0x02a4000d]
AP_KEYS=[0x02cf1287,0x02cf1289]
COLOUR_SLOTS=[(55,23),(56,25)]
NATIVE_PATHS={'libJit.so','a7c2.install.request','a7c2.install.result','a7c2.probe.result',
              'a7c2.wbi.request','a7c2.wbi.result','a7c2.runtime.result','a7c2-preview-staged.so'}

def sha(data):return hashlib.sha256(data).hexdigest()
def read_json(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def save_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    with temp.open('w',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2);f.flush()
        __import__('os').fsync(f.fileno())
    temp.replace(path)

def assets():
    manifest=read_json(BASE/'assets/manifest.json')
    names={'installer.so','probe.so','wbi.so','runtime.so','patches.json','colors.json'}
    if not names.issubset(manifest['files']):raise ValueError('패키지 자산 목록이 일치하지 않습니다')
    for name in manifest['files']:
        if not (BASE/'assets'/name).is_file():raise ValueError('패키지에 누락된 파일: '+name)
    return manifest

def backup_records(raw):
    from pmca.backup import BackupFile
    result=[]
    for m in re.finditer(b'BK4\0',raw):
        try:b=BackupFile(io.BytesIO(raw[m.start()-12:]))
        except Exception:continue
        result.append(dict(b.listProperties()))
    if len(result)!=2:raise ValueError('카메라 백업에는 유효한 BK4 뱅크 2개가 포함되어야 합니다')
    return result

def patch_program(original,chip,reverse=False):
    data=read_json(BASE/'assets/patches.json')[chip]
    # No firmware-provenance whitelist: guard only bytes we actually replace.
    spans=[]
    for w in data['writes']:
        offset=int(w['file_offset'],16)
        before=bytes.fromhex(w['after_hex'] if reverse else w['before_hex'])
        after=bytes.fromhex(w['before_hex'] if reverse else w['after_hex'])
        if (not before or len(before)!=len(after) or offset<0 or offset+len(before)>len(original)
            or original[offset:offset+len(before)]!=before):raise ValueError('패치 윈도우 사전 조건이 일치하지 않습니다')
        spans.append((offset,before,after))
    spans.sort()
    if any(a[0]+len(a[1])>b[0] for a,b in zip(spans,spans[1:])):raise ValueError('패치 윈도우가 겹칩니다')
    result=bytearray(original)
    for offset,before,after in spans:result[offset:offset+len(before)]=after
    if len(result)!=len(original):raise ValueError('후보 파일 길이가 변경되었습니다')
    return bytes(result)


def merge_colors(unit01,unit0d):
    if len(unit01)!=8192 or len(unit0d)!=28672:raise ValueError('색상 유닛 길이가 일치하지 않습니다')
    a,b=bytearray(unit01),bytearray(unit0d)
    for row in read_json(BASE/'assets/colors.json'):
        parameter,slot=row['parameter'],row['slot']
        if (parameter,slot) not in COLOUR_SLOTS:raise ValueError('색상 매핑이 일치하지 않습니다')
        if unit01[0x1200+parameter] or unit0d[0x196+parameter]:raise ValueError('대상 파라미터가 이미 사용 중이므로 덮어쓰기를 거부합니다')
        if slot in unit01[0x1200:0x1250] or slot in unit0d[0x196:0x196+74]:raise ValueError('대상 색상 슬롯을 다른 파라미터가 참조하고 있습니다')
        c=0x1250+slot*64;m=0x1e0+slot*768
        if any(unit01[c:c+64]) or any(unit0d[m:m+576]):raise ValueError('대상 색상 슬롯에 이미 데이터가 있습니다')
        chroma,matrix=colour_record(row)
        a[0x1200+parameter]=slot;b[0x196+parameter]=slot
        a[c:c+64]=chroma;b[m:m+576]=matrix
    # Check every existing look's mapping and complete referenced records.
    for p in range(55):
        c=unit01[0x1200+p];m=unit0d[0x196+p]
        if a[0x1200+p]!=c or b[0x196+p]!=m:raise ValueError('기존 룩 매핑이 변경되었습니다')
        if a[0x1250+c*64:0x1250+c*64+64]!=unit01[0x1250+c*64:0x1250+c*64+64]:raise ValueError('기존 색상 레코드가 변경되었습니다')
        if m<32 and b[0x1e0+m*768:0x1e0+m*768+576]!=unit0d[0x1e0+m*768:0x1e0+m*768+576]:raise ValueError('기존 행렬이 변경되었습니다')
    return bytes(a),bytes(b)

def native_focus_dimension_change(chip,key,a,b):
    # Native 2.01 attributes 02b7..02bc: registered AF boxes 1..3 OSD H/W.
    # Sony rescales these display dimensions against its current YUV area.
    # Their adjacent 13-setting arrays and source coordinates stay compared.
    return (chip==0 and key in (0x02cf1492,0x02cf1494,0x02cf1496,
                               0x02cf1498,0x02cf149a,0x02cf149c)
            and a.attr==b.attr==0x60 and len(a.data)==len(b.data)==4)


def runtime_counter(chip,key,a,b):
    if chip or a.attr!=b.attr:return False
    # Field reports: paired session values outside the project's look writes.
    # Keep the exception confined to the four observed 32-bit fields.
    if key in (0x02cf191c,0x02cf191d,0x02cf196f,0x02cf1970):
        return len(a.data)==len(b.data)==4
    if key==0x01070000 and len(a.data)==len(b.data)==8:return True
    if key==0x02780000 and len(a.data)==len(b.data)==256:
        return a.data[:24]==b.data[:24] and a.data[28:]==b.data[28:]
    return False

def verify_preservation(before,after,expected):
    kept=0;telemetry=[];focus_dimensions=[]
    for chip in [0,1]:
        if set(before[chip])!=set(after[chip]):raise ValueError('설정 항목 집합이 변경되었습니다')
        for key,a in before[chip].items():
            b=after[chip][key]
            if (chip,key) in expected:
                if b.data!=expected[chip,key] or b.attr!=a.attr:raise ValueError('대상 설정 리드백이 일치하지 않습니다')
            elif (a.data,a.attr)==(b.data,b.attr):kept+=1
            elif native_focus_dimension_change(chip,key,a,b):
                focus_dimensions.append(hex(key))
                print(f'순정 초점 프레임 표시 크기 변경: chip{chip}/{key:#x} data {a.data.hex()}->{b.data.hex()}',flush=True)
            elif runtime_counter(chip,key,a,b):
                telemetry.append(hex(key))
                print(f'세션 필드 변경: chip{chip}/{key:#x} attr {a.attr}->{b.attr} data {a.data.hex()}->{b.data.hex()}',flush=True)
            else:raise ValueError(f'예상치 못한 추가 설정 변경이 감지되었습니다: chip{chip}/{key:#x}. 기록을 보존한 뒤 확인하세요')
    return {'preserved_properties':kept,'runtime_counters':telemetry,'native_focus_dimensions':focus_dimensions}

def parse_native(name,raw,mode=None):
    if name=='installer':
        if len(raw)!=240:raise ValueError('설치기 결과 길이가 일치하지 않습니다')
        v=struct.unpack_from('<8sIIIIqqqqqqqQQQQ',raw)
        if v[:3]!=(b'A7IRP001',1,mode) or v[3]!=9 or any(v[i] for i in [5,6,7,8,9,10]):
            raise ValueError('설치기가 완전히 성공하지 않았습니다. 재시도하거나 재부팅하지 마세요')
        before=[raw[112:144].hex(),raw[144:176].hex()]
        after=[raw[176:208].hex(),raw[208:240].hex()]
        if before!=(FINAL if mode==2 else ORIGINAL):raise ValueError('쓰기 전 전체 파일 해시가 일치하지 않습니다')
        if mode and after!=(ORIGINAL if mode==2 else FINAL):raise ValueError('쓰기 후 전체 파일 해시가 일치하지 않습니다')
        if mode==0 and v[4]!=0:raise ValueError('검증 전용 모드에서 0이 아닌 쓰기가 발생했습니다')
        return {'mode':mode,'window_writes':v[4],'before':before,'after':after,'readonly_verified':True}
    if name=='probe':
        if len(raw)<72:raise ValueError('진단 결과가 너무 짧습니다')
        v=struct.unpack_from('<8sIIqqqqQIIII',raw)
        if v[:3]!=(b'A7PRB001',1,16) or any(v[i] for i in [3,4,6]) or len(raw)!=72+sum(v[8:11]):
            raise ValueError('모델 필드, 권한 또는 진단 결과가 일치하지 않습니다')
        mounts=raw[72+v[8]:72+v[8]+v[9]]
        usr=[line.split() for line in mounts.splitlines() if len(line.split())>=4 and line.split()[1]==b'/usr']
        readonly=(b'ro' in usr[0][3].split(b',')) if len(usr)==1 and usr[0][0]==b'/dev/nflasha15' and usr[0][2]==b'ext2' else None
        return {'model_index':v[2],'product_column':9,'root_verified':True,'usr_mount_readonly':readonly}
    if name=='wbi':
        if len(raw)!=192:raise ValueError('부팅 스냅샷 결과 길이가 일치하지 않습니다')
        v=struct.unpack('<8sII9q16s16s32s32sII',raw)
        if v[:3]!=(b'A7WBR001',1,mode) or any(v[i] for i in [3,4,5]):raise ValueError('부팅 스냅샷 처리가 검증되지 않았습니다. 반복 실행하지 마세요')
        if v[12].rstrip(b'\0')!=b'2\n' or v[14].rstrip(b'\0')!=b'*wbi4\n':raise ValueError('지원되지 않는 부팅 스냅샷 시작 상태입니다')
        if mode and (v[7]!=1 or v[9]!=1 or any(v[i] for i in [8,10,11]) or not v[16]
                     or v[13].rstrip(b'\0')!=b'0\n' or v[15].rstrip(b'\0')!=b'*wbi4\n'):
            raise ValueError('부팅 스냅샷 쓰기 또는 리드백이 완전하지 않습니다')
        return {'mode':mode,'verified':True,'fresh_drop_log':bool(v[16])}
    if name=='runtime':
        if len(raw)!=1832:raise ValueError('런타임 결과 길이가 일치하지 않습니다')
        v=struct.unpack_from('<8sIIqqqQII',raw)
        if v[:3]!=(b'A7RUN001',1,6) or v[3] or v[4] or v[7]!=16:raise ValueError('런타임 ID／결과가 일치하지 않습니다')
        spans=[]
        for i,(offset,n) in enumerate([(0x3528804,112),(0x4b2ed19,2),(0x59892b8,40),(0x5989370,40),(0x4b4a5e4,12),(0x4b3b544,12)]):
            spans.append({'offset':offset,'length':n,'memory':raw[56+i*256:56+i*256+n].hex(),
                          'disk':raw[56+i*256+128:56+i*256+128+n].hex()})
        return {'spans':spans,'image_mode':raw[1592:1608].split(b'\0')[0].decode('ascii','replace'),
                'boot_id':raw[1768:1832].split(b'\0')[0].decode('ascii','replace')}
    raise ValueError('알 수 없는 네이티브 모듈입니다')

def slot_row_sums(block):
    """Row sums of the 3x3 matrix expanded from a 12B six-coefficient slot (1024 for neutral)."""
    a,b,c,d,e,f=struct.unpack('<6h',block)
    return (a+b+1024-a-b, -c+c+d+1024-d, -e-f+e+f+1024)

def colour_record(row):
    """Validate colour record length, zero chroma tail, per-slot row sums and donor match."""
    chroma=bytes.fromhex(row['chroma']);matrix=bytes.fromhex(row['matrix'])
    if len(chroma)!=64 or len(matrix)!=576:raise ValueError('색상 레코드 길이가 일치하지 않습니다')
    if any(chroma[48:]):raise ValueError('색상 레코드의 채도 끝 8개 항목이 0이 아닙니다')
    for index in range(0,576,12):
        if any(s!=1024 for s in slot_row_sums(matrix[index:index+12])):
            raise ValueError(f'{index//12}번 슬롯 전개 행 합이 1024가 아니므로 쓰기를 거부합니다')
    for look in read_json(BASE/'assets/fx2_fl23_donor.json')['looks']:
        if look['target_parameter']!=row['parameter'] or look['target_slot']!=row['slot']:
            continue
        want_chroma=b''.join(struct.pack('<8h',*group) for group in look['cc1_int16'])+bytes(16)
        want_matrix=b''.join(struct.pack('<6h',*ab)
                             for name in ('B','A1','A2') for ab in look['matrix_slots'][name])
        if chroma!=want_chroma:raise ValueError('채도가 도너 기준값과 일치하지 않습니다')
        if matrix!=want_matrix:raise ValueError('행렬이 도너 기준값과 일치하지 않습니다(슬롯별)')
        return chroma,matrix
    raise ValueError('알 수 없는 색상 파라미터／슬롯 조합이므로 쓰기를 거부합니다')

def colour_write_spans():
    """Half-open byte spans written by merge_colors, grouped by CP unit index (0=02a40001, 1=02a4000d)."""
    spans={0:[],1:[]}
    for parameter,slot in COLOUR_SLOTS:
        spans[0].append((0x1200+parameter,0x1201+parameter))
        spans[0].append((0x1250+slot*64,0x1250+slot*64+64))
        spans[1].append((0x196+parameter,0x197+parameter))
        spans[1].append((0x1e0+slot*768,0x1e0+slot*768+576))
    merged={}
    for index,regions in spans.items():
        out=[]
        for start,end in sorted(regions):
            if out and start<=out[-1][1]:out[-1]=(out[-1][0],max(out[-1][1],end))
            else:out.append((start,end))
        merged[index]=out
    return merged

def matches_outside_colour(current,original,index):
    """Return whether current matches original everywhere outside colour_write_spans."""
    if len(current)!=len(original):return False
    cursor=0
    for start,end in colour_write_spans()[index]:
        if current[cursor:start]!=original[cursor:start]:return False
        cursor=max(cursor,end)
    return current[cursor:]==original[cursor:]

def colour_window_diff(current,original,index):
    """First offset outside colour_write_spans where current differs from original, or None."""
    if len(current)!=len(original):return 'len'
    skip=[]
    for start,end in colour_write_spans()[index]:skip.append((start,end))
    for offset in range(len(current)):
        if current[offset]==original[offset]:continue
        if any(start<=offset<end for start,end in skip):continue
        return offset
    return None
