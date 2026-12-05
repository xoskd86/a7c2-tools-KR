"""Daily material writes use the installed API; legacy package helpers stay offline.

Host baselines are retained for explicit offline compilation and version-restore
packages. They are not prerequisites for daily look or sound API operations.
"""
import base64
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import uuid
from . import VERSION

from .paths import ROOT,write_json


def allowed(path):
    if path in ('/cp/cpapp-b.bin','/setting/updater/dat4'):return True
    if path.startswith('/usr/share/app/'):
        from looktool.nameworker import filenames
        from .iconresources import NAMES
        return path in {'/usr/share/app/'+name for name in (*filenames(),*NAMES)}
    return path in {'/usr/share/avsystemsound/'+name for name in
                    ('custom.txt','custom-shutter.bin','custom-shutter-a.bin','custom-shutter-b.bin')}


class Connection:
    def __init__(self,ip,client_private,host_public,workspace,*,password=None):
        from .actions.ssh import engine
        self.ip=engine().ipv4(ip)
        self.workspace=Path(workspace);self.workspace.mkdir(parents=True,exist_ok=True)
        if not client_private:
            from .identity import SSH_PASSWORD
            self.password=SSH_PASSWORD if password is None else password
            self.host_public=Path(host_public) if host_public else None
            return
        public=json.loads(Path(host_public).read_text(encoding='utf-8'))
        if public.get('algorithm')!='ssh-ed25519' or public.get('port')!=2222:
            raise ValueError('Select the host-public.json from this local firmware build')
        blob=base64.b64decode(public['public_key'],validate=True)
        if len(blob)!=51 or blob[:19]!=b'\0\0\0\x0bssh-ed25519\0\0\0\x20':raise ValueError('Invalid pinned SSH host key')
        known=self.workspace/'known_hosts'
        known.write_text('[%s]:2222 ssh-ed25519 %s\n'%(self.ip,base64.b64encode(blob).decode()),encoding='ascii')
        executable=shutil.which('ssh')
        if not executable:raise ValueError('PC에 OpenSSH 클라이언트가 필요합니다')
        self.command=[executable,'-F','NUL' if sys.platform=='win32' else '/dev/null',
                      '-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
                      '-o','ConnectTimeout=10','-o','UserKnownHostsFile='+str(known),
                      '-p','2222','-i',str(Path(client_private).resolve()),'root@'+self.ip]

    def _password_command(self,command,data=None):
        import paramiko
        client=paramiko.SSHClient()
        if self.host_public:
            public=json.loads(self.host_public.read_text(encoding='utf-8'))
            if public.get('algorithm')!='ssh-ed25519' or public.get('port')!=2222:raise ValueError('SSH host identity differs')
            key=paramiko.Ed25519Key(data=base64.b64decode(public['public_key'],validate=True))
            client.get_host_keys().add('['+self.ip+']:2222','ssh-ed25519',key)
        else:
            known=self.workspace.parent/'camera-known-hosts'
            known.touch(exist_ok=True);client.load_host_keys(str(known))
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(self.ip,port=2222,username='root',password=self.password,allow_agent=False,
                look_for_keys=False,timeout=10,auth_timeout=10,banner_timeout=10)
            stdin,stdout,stderr=client.exec_command(command,timeout=120)
            if data is not None:stdin.write(data);stdin.flush()
            stdin.channel.shutdown_write()
            output=stdout.read();error=stderr.read();code=stdout.channel.recv_exit_status()
            return subprocess.CompletedProcess([],code,output,error)
        finally:client.close()

    def execute(self,command,data=None):
        if hasattr(self,'password'):done=self._password_command(command,data)
        else:done=subprocess.run([*self.command,command],input=data,capture_output=True,timeout=120)
        if done.returncode:raise RuntimeError('SSH command failed: '+done.stderr.decode(errors='replace')[-1800:])
        return done.stdout

    def execute_api(self,command,data=None):
        done=(self._password_command(command,data) if hasattr(self,'password') else
              subprocess.run([*self.command,command],input=data,capture_output=True,timeout=120))
        try:result=json.loads(done.stdout.decode('utf-8'))
        except (ValueError,UnicodeError) as exc:
            raise RuntimeError('Camera command did not return a result: '+done.stderr.decode(errors='replace')[-1200:]) from exc
        if not isinstance(result,dict) or (done.returncode and result.get('state')!='failed'):
            raise RuntimeError('Camera command result differs from its exit status')
        return result

    def read(self,path,missing=False):
        if path not in ('/proc/self/mounts','/proc/sys/kernel/random/boot_id') and not allowed(path):
            raise ValueError('File outside the SSH update scope')
        command='cat '+shlex.quote(path)
        if missing:command='if test -f '+shlex.quote(path)+'; then '+command+'; fi'
        return self.execute(command)


def baseline(folder):
    from looktool.devicesession import modules
    folder=Path(folder).resolve()
    manifest=json.loads((folder/'baseline.private.json').read_text(encoding='utf-8'))
    if (manifest.get('schema'),manifest.get('model'),manifest.get('version'))!=(
            'a7c2-ssh-update-baseline/1','ILCE-7CM2','2.01'):raise ValueError('로컬 빌드로 생성된 baseline 폴더를 선택하세요')
    current={name:(folder/name).read_bytes() for name in manifest['files']}
    from looktool import fixedbankcode
    if fixedbankcode.present(current['cpapp-b.bin']):
        fixedbankcode.inspect(current['cpapp-b.bin']);records=None
    else:
        records=modules()[1].backup_records(current['settings-ram.bin'])
        for chip,fields in enumerate(manifest['wanted']):
            for key,value in fields.items():records[chip][int(key)]=records[chip][int(key)]._replace(data=bytes.fromhex(value))
    return folder,current,records,manifest


def compile_look(folder,operations,output):
    from looktool import bundle
    from .lookbatch import options as batch_options
    options=batch_options(operations,allow_menu_icons=True)
    folder,current,records,manifest=baseline(folder)
    options,selected=bundle.documents(options,allow_menu_icons=True)
    icons={row['slot']:row['document']['menu_icon'] for row in selected if row['document'].get('menu_icon') is not None}
    colors=[dict(row,document={k:v for k,v in row['document'].items() if k!='menu_icon'}) for row in selected]
    from looktool import fixedbank,fixedbankcode,device_layout,resources
    fixed=fixedbankcode.present(current['cpapp-b.bin'])
    if fixed:
        if options.get('reset_slots'):raise ValueError('기본값으로 복원하려면 펌웨어를 다시 생성하세요')
        identity=device_layout.structural(current['appFw.so'],current['cpapp-b.bin'])
        if any(not identity['mask']>>(row['slot']-1)&1 for row in colors):raise ValueError('선택한 슬롯이 현재 고정 룩 범위에 없습니다')
        target=dict(current);cp=current['cpapp-b.bin']
        image=fixedbank.update_documents(cp,fixedbank.extract_cp(cp),{r['slot']:r['document']for r in colors})
        target['cpapp-b.bin']=fixedbank.replace_cp(cp,image)
        names={r['slot']:r['name']for r in colors}
        for filename in bundle.resources_files():
            key='resources/'+filename;parsed=resources.decode(current[key])
            if any(parsed['entries'].get(identity['label_ids'][s-1],{}).get('text')!=n for s,n in names.items()):
                target[key]=resources.rename(current[key],names,identity['label_ids'])[0]
    else:target,wanted,rename=bundle.plan(current,records,options,colors)
    if icons:
        from .iconresources import replace,NAMES
        images={name:current['images/'+name] for name in NAMES if 'images/'+name in current}
        target.update({'images/'+name:raw for name,raw in replace(images,icons).items()})
    if target['appFw.so']!=current['appFw.so']:
        raise ValueError('선택한 룩은 기본 펌웨어 업데이트가 필요합니다. 먼저 PC에서 펌웨어 후보를 다시 생성하세요')
    result={}
    for name,raw in target.items():
        if raw==current[name]:continue
        path='/cp/cpapp-b.bin' if name=='cpapp-b.bin' else '/usr/share/app/'+name.split('/',1)[1] if name.startswith(('resources/','images/')) else None
        if path is None or not allowed(path):raise ValueError('Look update exceeded its resource scope')
        result[path]=(current[name],raw)
    return save_package(result,output,'looks',source_baseline=folder,look_storage='cp-fixed-v1'if fixed else None)


def compile_sound(folder,payload,selection,csv,output):
    import targeted_sound
    folder,current,records,manifest=baseline(folder)
    programs,edits=targeted_sound.program_plan(current['appFw.so'],current['cpapp-b.bin'],selection)
    if programs['appFw.so']!=current['appFw.so']:
        raise ValueError('기본 펌웨어에 커스텀 사운드 로더가 아직 포함되어 있지 않습니다. 먼저 PC에서 펌웨어 후보를 다시 생성하세요')
    raw=Path(payload).read_bytes()
    audio,configuration,name,rows=targeted_sound.configuration(csv,raw,selection,installed=bool(csv))
    updates={'/usr/share/avsystemsound/'+name:(None,audio),
             '/usr/share/avsystemsound/custom.txt':(csv or None,configuration)}
    if programs['cpapp-b.bin']!=current['cpapp-b.bin']:
        updates['/cp/cpapp-b.bin']=(current['cpapp-b.bin'],programs['cpapp-b.bin'])
    return save_package(updates,output,'sound',source_baseline=folder)


def compile_sound_switch(folder,selection,enabled,output):
    import candidate
    folder,current,records,manifest=baseline(folder)
    if selection=='mechanical':programs=candidate.mechanical(current['appFw.so'],current['cpapp-b.bin'],enabled)
    elif selection=='electronic':
        programs=(candidate.patch if enabled else candidate.disable)(current['appFw.so'],current['cpapp-b.bin'])
    else:raise ValueError('Select mechanical or electronic speaker sound')
    if programs['appFw.so']!=current['appFw.so']:raise ValueError('Sound switch requires a matching local firmware baseline')
    updates={} if programs['cpapp-b.bin']==current['cpapp-b.bin'] else {
        '/cp/cpapp-b.bin':(current['cpapp-b.bin'],programs['cpapp-b.bin'])}
    return save_package(updates,output,'sound-switch',source_baseline=folder)


def prepare_version_restore(connection,output,*,source_version=VERSION,target_version='2.00'):
    """Use Sony's two-byte VersionFile format, not a display-string patch."""
    from .firmwarelocal import version_bytes
    major,minor=version_bytes(source_version);expected=bytes((minor,major))
    major,minor=version_bytes(target_version);target=bytes((minor,major))
    actual=connection.read('/setting/updater/dat4')
    if actual!=expected:raise ValueError('현재 업데이터 버전이 '+source_version+'이 아닙니다. 이번에는 버전 정보를 쓰지 않았습니다')
    result=save_package({'/setting/updater/dat4':(actual,target)},output,'version',source_baseline='')
    result.update(source_version=source_version,target_version=target_version,mode='firmware_version',
        version_only=True,factory_restored=False,updater_trust_restored=False)
    write_json(Path(output)/'update.private.json',{k:v for k,v in result.items() if k!='workspace'})
    return result


def save_package(updates,output,kind,*,source_baseline,look_storage=None):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    rows=[]
    # New audio is published first, the single referencing CSV last.
    for index,(path,(before,after)) in enumerate(sorted(updates.items(),key=lambda x:(look_storage=='cp-fixed-v1'and x[0]=='/cp/cpapp-b.bin',x[0].endswith('/custom.txt'),x[0]))):
        if not allowed(path):raise ValueError('Unexpected update target')
        after_name='file-%03d.after.bin'%index;(output/after_name).write_bytes(after)
        before_name=None
        if before is not None:
            before_name='file-%03d.before.bin'%index;(output/before_name).write_bytes(before)
        rows.append(dict(path=path,before=before_name,after=after_name))
    report=dict(schema='a7c2-ssh-resource-update/1',kind=kind,phase='PREPARED',
                source_baseline=str(source_baseline),rows=rows,camera_io=False,
                physical_tested=False,reload_required=True)
    if look_storage:report['look_storage']=look_storage
    write_json(output/'update.private.json',report)
    return dict(report,workspace=str(output))


def apply(folder,connection):
    """Publish once; full staged and committed bytes are read back on the host."""
    folder=Path(folder);state=json.loads((folder/'update.private.json').read_text(encoding='utf-8'))
    if state.get('schema')!='a7c2-ssh-resource-update/1' or state.get('phase')!='PREPARED':
        raise ValueError('Preserve the previous SSH update; do not replay an attempted transaction')
    state.update(phase='ATTEMPTED',journal=[])
    def record(event,**data):
        state['journal'].append(dict(event=event,**data));write_json(folder/'update.private.json',state)
    record('intent_saved_before_ssh')
    try:
        boot=connection.read('/proc/sys/kernel/random/boot_id').decode().strip()
        if not re.fullmatch(r'[a-f0-9-]{36}',boot):raise ValueError('Missing SSH boot identity')
        state['source_boot_id']=boot
        if not state['rows']:
            state.update(phase='LOADED',camera_io=True,next_baseline=state['source_baseline'])
            record('already_matches_no_publication')
            return dict(state,workspace=str(folder))
        # Shared with the small on-camera command. Acquire before reading preimages.
        lock='/tmp_wbshd/a7c2-resource-update.lock'
        connection.execute('umask 077; mkdir '+lock);record('remote_lock_created')
        for row in state['rows']:
            if not allowed(row['path']):raise ValueError('Unexpected update path')
            actual=connection.read(row['path'],missing=row['before'] is None)
            expected=(folder/row['before']).read_bytes() if row['before'] else b''
            if actual!=expected:raise ValueError('카메라 파일이 로컬 업데이트 기준선과 다릅니다: '+row['path'])
        mounts=connection.read('/proc/self/mounts').decode()
        affected={'/'+row['path'].split('/')[1] for row in state['rows']}
        readonly={part for line in mounts.splitlines() if len(parts:=line.split())>3
                  and (part:=parts[1]) in affected and 'ro' in parts[3].split(',')}
        # One root-owned lock per active boot. An unknown result leaves it in
        # place for review; no automatic force-unlock or repeated publication.
        for part in sorted(readonly):connection.execute('mount -o remount,rw '+part);record('remounted_rw',path=part)
        nonce=uuid.uuid4().hex[:12]
        for row in state['rows']:
            target=row['path'];staged=target+'.a7c2-'+nonce+'.new';after=(folder/row['after']).read_bytes()
            # Fixed allowlist targets determine this temporary pathname.
            command='umask 077; test ! -e '+shlex.quote(staged)+' && cat > '+shlex.quote(staged)
            record('stage_intent',path=target)
            connection.execute(command,after)
            actual=connection.execute('cat '+shlex.quote(staged))
            if actual!=after:raise ValueError('SSH staged file readback differs: '+target)
            connection.execute('chmod 644 '+shlex.quote(staged)+' && sync')
            record('publish_intent',path=target)
            connection.execute('mv -f '+shlex.quote(staged)+' '+shlex.quote(target)+' && sync')
            if connection.read(target)!=after:raise ValueError('SSH published file readback differs: '+target)
            record('published_bytes_verified',path=target)
        for part in sorted(readonly):connection.execute('mount -o remount,ro '+part);record('remounted_ro',path=part)
        connection.execute('rmdir '+lock);record('remote_lock_removed')
        state.update(phase='AWAITING_RELOAD',camera_io=True)
        if state['kind']=='looks':
            from .cameraapi import LOOK_RESTART_MESSAGE
            state.update(mode='look_update',restart_method='battery_removal',live_reload=False,
                         runtime_verified=False,message=LOOK_RESTART_MESSAGE)
        write_json(folder/'update.private.json',state)
        return dict(state,workspace=str(folder))
    except BaseException as exc:
        state.update(phase='NEEDS_REVIEW',error=type(exc).__name__+': '+str(exc))
        write_json(folder/'update.private.json',state)
        raise


def verify_reload(folder,connection):
    folder=Path(folder);state=json.loads((folder/'update.private.json').read_text(encoding='utf-8'))
    if state.get('schema')!='a7c2-ssh-resource-update/1' or state.get('phase')!='AWAITING_RELOAD':
        raise ValueError('먼저 선택한 SSH 업데이트를 완료한 뒤 재로드를 확인하세요')
    boot=connection.read('/proc/sys/kernel/random/boot_id').decode().strip()
    if not re.fullmatch(r'[a-f0-9-]{36}',boot) or boot==state['source_boot_id']:
        raise ValueError('새 콜드 부팅이 아직 관찰되지 않았습니다. 디스크 리드백만으로 재로드가 완료된 것으로 간주하지 않습니다')
    for row in state['rows']:
        if connection.read(row['path'])!=(folder/row['after']).read_bytes():
            raise ValueError('재시작 후 리소스가 이번 업데이트 대상과 다릅니다: '+row['path'])
    if state['kind']=='version':
        state.update(phase='LOADED',verified_boot_id=boot,physical_official_upgrade_verified=False)
        write_json(folder/'update.private.json',state)
        return dict(state,workspace=str(folder))
    old=Path(state['source_baseline']);next_baseline=folder/'next-baseline'
    if not next_baseline.exists():
        staging=folder/('next-baseline-'+uuid.uuid4().hex[:8]+'.new')
        shutil.copytree(old,staging)
        for row in state['rows']:
            from .iconresources import NAMES
            name=('cpapp-b.bin' if row['path']=='/cp/cpapp-b.bin' else
                  'images/'+Path(row['path']).name if Path(row['path']).name in NAMES else
                  'resources/'+Path(row['path']).name if row['path'].startswith('/usr/share/app/') else
                  'audio/'+Path(row['path']).name)
            path=staging/name;path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes((folder/row['after']).read_bytes())
        staging.rename(next_baseline)
    state.update(phase='LOADED',verified_boot_id=boot,next_baseline=str(next_baseline),
                 runtime_verified=False,physical_photo_verified=False,
                 message='재시작 후 파일 리드백이 일치합니다. 카메라에서 색상, 이름, 아이콘을 확인하세요. 파일 확인이 실행 데이터 검증을 뜻하지는 않습니다.')
    write_json(folder/'update.private.json',state)
    return dict(state,workspace=str(folder))


def run(action,args,job):
    """Desktop routing; compile commands are local and never create a connection."""
    from .worker import setup_runtime
    setup_runtime()
    sys.path.insert(0,str(ROOT/'src/shutter_sound'))
    output=Path(args['workspace'])
    if action in ('ssh_sound_custom','ssh_sound_switch','ssh_sound_task','ssh_save_looks'):
        from .cameraoperations import run as api_run
        return api_run(action,args,job)
    if action=='ssh_compile_looks':
        operations=args.get('operations',[])
        if not operations or any(row.get('action')!='write' for row in operations):
            raise ValueError('SSH로 업데이트할 A7Look 슬롯을 추가하세요. 기본값 복원은 로컬 펌웨어를 다시 생성하세요')
        result=compile_look(args['baseline'],operations,output)
    elif action=='ssh_compile_sound':
        import media
        conversion=Path(job)/'converted-audio'
        media.convert(args['source'],conversion,start=float(args.get('start',0)),
                      duration=float(args.get('duration',.08)),peak=float(args.get('peak',.4)))
        csv=Path(args['baseline'])/'audio/custom.txt'
        result=compile_sound(args['baseline'],conversion/'custom-native.private.bin',args['selection'],
                             csv.read_bytes() if csv.exists() else b'',output)
    elif action=='ssh_compile_sound_switch':
        result=compile_sound_switch(args['baseline'],args['selection'],bool(args['enabled']),output)
    elif action in ('ssh_apply_update','ssh_verify_update','ssh_connect','ssh_prepare_version','ssh_restore_version'):
        connection=Connection(args['bind_ip'],args['client_private'],args['host_public'],Path(job)/'ssh-connection')
        if action=='ssh_restore_version':
            prepare_version_restore(connection,output,source_version=args.get('source_version',VERSION),target_version='2.00')
            result=apply(output,connection)
            result.update(mode='card_recovery',version_only=True,factory_restored=False,updater_trust_restored=False,
                card_update_required=True,target_version='2.00',
                message='버전 준비가 완료되었습니다. 본체 프로그램은 아직 복구되지 않았으므로 수동 카드 업데이트가 필요합니다.')
        elif action=='ssh_prepare_version':
            result=prepare_version_restore(connection,output,source_version=args.get('source_version',VERSION),
                                           target_version=args.get('target_version','2.00'))
        elif action=='ssh_connect':
            response=connection.execute("printf 'A7C2_SSH_OK\\n'; /bin/busybox uname -m; /bin/busybox grep '^Uid:' /proc/self/status; cat /proc/sys/kernel/random/boot_id")
            lines=response.decode('ascii').splitlines()
            if len(lines)!=4 or lines[:2]!=['A7C2_SSH_OK','aarch64'] or not re.fullmatch(r'Uid:\s+0\s+0\s+0\s+0\s*',lines[2]) or not re.fullmatch(r'[a-f0-9-]{36}',lines[3]):
                raise ValueError('SSH architecture/root/boot identity response differs')
            result=dict(phase='SSH_VERIFIED',workspace=str(output),camera_io=True,persistent_startup=False,
                        wifi_trigger=True,
                        source_boot_id=lines[3],firmware_written=False)
        elif action=='ssh_apply_update':result=apply(output,connection)
        else:result=verify_reload(output,connection)
    else:raise ValueError('Unknown SSH resource action: '+action)
    write_json(Path(job)/'backend-workspace.private.json',dict(action=action,workspace=str(output)))
    return result


def run_sound(action,args,job):
    """Compatibility entry for the shared daily API workflow."""
    from .cameraoperations import run as api_run
    return api_run(action,args,job)


def sound_baseline(source,output,connection):
    """Advance host sound references after reload; retain look/resource references."""
    target=Path(output)/'next-baseline'
    staging=Path(output)/'next-baseline.pending'
    shutil.copytree(source,staging)
    (staging/'cpapp-b.bin').write_bytes(connection.read('/cp/cpapp-b.bin'))
    audio=staging/'audio';audio.mkdir(exist_ok=True)
    for name in ('custom.txt','custom-shutter.bin','custom-shutter-a.bin','custom-shutter-b.bin'):
        raw=connection.read('/usr/share/avsystemsound/'+name,missing=True)
        if raw:(audio/name).write_bytes(raw)
        else:(audio/name).unlink(missing_ok=True)
    staging.rename(target)
    return str(target)
