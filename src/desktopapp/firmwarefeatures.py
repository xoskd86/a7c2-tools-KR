"""Offline feature dependencies and byte ownership for the final firmware."""
import base64
import copy
from pathlib import Path


def options(args):
    from .firmwaresound import selection
    selection(args)
    custom=bool(args.get('custom_looks',bool(args.get('preset_pack') or args.get('looks'))))
    if args.get('voice_cleanup') is False:
        raise ValueError('로컬 펌웨어는 접근성 음성 오디오를 제거하고 음성 가이드를 비활성화해야 합니다')
    if (args.get('ssh') or args.get('preset_pack') or args.get('looks')) and not custom:
        raise ValueError('Sony Imaging Cloud 인터페이스와 룩 리소스는 커스텀 크리에이티브 룩 활성화가 필요합니다')
    if args.get('precapture'):
        raise ValueError('사전 촬영 브랜치는 아직 통합 및 연속 흐름 검증이 끝나지 않아 이번에는 펌웨어를 생성하지 않습니다(다른 옵션은 무시되지 않음)')
    fixed=bool(args.get('fixed_looks',custom))
    if fixed and not custom:raise ValueError('고정 룩 데이터 영역은 커스텀 크리에이티브 룩 활성화가 필요합니다')
    return dict(custom_looks=custom,fixed_looks=fixed,vertical=bool(args.get('vertical')),voice_cleanup=True,precapture=False,
                ssh=bool(args.get('ssh')),sound=bool(args.get('sound')),fl23=bool(args.get('fl23',True)),
                whitebalance=bool(args.get('whitebalance')))


class Composition:
    """A later feature may not replace bytes already assigned to another feature."""
    def __init__(self,current):
        self.current=dict(current);self.owners={};self.rows=[]

    def apply(self,name,changes,*,replaces=()):
        from looktool.checkpointworker import differences
        rows=[]
        for filename,after in changes.items():
            before=self.current[filename]
            if len(before)!=len(after):raise ValueError('Feature resized a program: '+name)
            for at,old,new in differences(before,after):
                # differences() coalesces nearby edits; ownership covers changed bytes only.
                for i,(a,b) in enumerate(zip(old,new)):
                    if a==b:continue
                    key=(filename,at+i)
                    if key in self.owners and self.owners[key]not in replaces:raise ValueError('기능 쓰기 충돌: '+name+' / '+self.owners[key]+' / '+filename+' / '+hex(at+i))
                    rows.append(key)
        for key in rows:self.owners[key]=name
        self.current.update(changes);self.rows.append(dict(feature=name,changed_bytes=len(rows)))


def neutral_looks(current,records):
    from looktool import device_layout,lookfile,photoformat,photobasis
    cp=device_layout.replace(current['appFw.so'],current['cpapp-b.bin'],{1:bytes(1215)},hash_checks=False,transitions=False)[2]['cpapp-b.bin']
    bank=photoformat.extract_bank(cp,records[1][0x02a40001].data,records[1][0x02a4000d].data,
        gamma_table_va=0x1209480,regular_row=0,still_row=10,color_parameter=0)[0]
    stage=photobasis.pack(bank)[1]
    return [dict(slot=i,name='ST',document=dict(schema=lookfile.SCHEMA,target=lookfile.TARGET,base='ST',name='ST',
        table_format=lookfile.FORMAT,table_base64=base64.b64encode(bytes(1215)).decode(),native_photo=copy.deepcopy(stage))) for i in range(1,7)]


def resources(current,records,features,selected=()):
    from looktool import voicelock,verticalpersist,nativebuild
    import sys
    result={'appFw.so':voicelock.patch(current['appFw.so'])}
    wanted=[voicelock.settings(current['appFw.so'],records),{}]
    wanted[0].update(verticalpersist.field(current['appFw.so'],records,features['vertical']))
    files={}
    icons={row['slot']:row['document']['menu_icon'] for row in selected if row['document'].get('menu_icon') is not None}
    if icons:
        from .menuicons import replace
        current=dict(current)
        for group in (0,1):
            name=f'image_{group:02d}_32_IPSX.uxc'
            changed,_=replace(current['images/'+name],icons,group=group,all_views=True)
            current['images/'+name]=changed
            files['/share/app/'+name]=changed
    if features['vertical']:
        sys.path.insert(0,str(nativebuild.ROOT/'src/vertical'))
        from verticaltool import portraitlayout,portraitgauge
        from . import portraitresources
        # Starting from official bytes: no old compensated AP layout is accepted.
        if portraitlayout.active(current['appFw.so']):raise ValueError('기존 세로 보정 패치는 독립 세로 리소스와 함께 사용할 수 없습니다')
        for at,expected in ((portraitgauge.OFFSET,portraitgauge.BEFORE),(portraitgauge.VERTICAL_OFFSET,portraitgauge.VERTICAL_BEFORE)):
            if current['appFw.so'][at:at+len(expected)]!=expected:raise ValueError('Native portrait gauge layout differs')
        for i,raw in enumerate(portraitresources.targets(icons)):
            files[f'/share/app/image_{i:02d}_23_IPSX.uxc']=raw
    elif features['custom_looks']:
        # The API updates all four icon banks even with portrait layout off.
        from . import portraitresources
        for group,raw in enumerate(portraitresources.targets(icons)[:2]):
            files[f'/share/app/image_{group:02d}_23_IPSX.uxc']=raw
    return result,wanted,files


def compose(current,records,args):
    from looktool import bundle,whitebalance,device_layout,photoio
    features=options(args);looks=args.get('looks',[])
    if args.get('preset_pack'):
        from .presets import resolve
        looks=resolve(dict(preset_pack=args['preset_pack'],looks=looks))['looks']
    selection,selected=bundle.documents(dict(fl23=features['fl23'],sound=features['sound'],looks=looks),allow_menu_icons=True)
    if features['custom_looks'] and not selected:selected=neutral_looks(current,records)
    target,wanted,_=bundle.plan(current,records,selection,selected)
    composition=Composition({n:current[n] for n in ('appFw.so','cpapp-b.bin')})
    composition.apply('looks-and-native-sound',{n:target[n] for n in composition.current})
    fixed=None
    if features['custom_looks']:
        from looktool import fixedlooks
        mask=device_layout.structural_ap(target['appFw.so'])['mask']
        composition.apply('fixed-creative-looks',{'appFw.so':fixedlooks.patch(target['appFw.so'],mask)},replaces=('looks-and-native-sound',))
        target.update(composition.current)
        fixed=fixedlooks.inspect(target['appFw.so'])
    if features['whitebalance']:
        composition.apply('whitebalance',{'cpapp-b.bin':whitebalance.plan(target['cpapp-b.bin'],True)})
        target.update(composition.current)
    if features['sound']:
        import boot_sound,targeted_sound
        composition.apply('sound-loader',{'appFw.so':boot_sound.patch(target['appFw.so'],targeted_sound.windows(target['appFw.so']))})
        target.update(composition.current)
    from .firmwaresound import prepare as prepare_sound
    sound_files,custom_sound=prepare_sound(args)
    if custom_sound:
        import targeted_sound
        sound_programs,_=targeted_sound.program_plan(target['appFw.so'],target['cpapp-b.bin'],custom_sound['selection'])
        composition.apply('custom-shutter-selection',sound_programs,replaces=('looks-and-native-sound','sound-loader'))
        target.update(composition.current)
    programs,fields,files=resources(target,records,features,selected)
    files.update(sound_files)
    composition.apply('voice-disable',programs);target.update(composition.current)
    for chip in (0,1):
        for key,value in fields[chip].items():
            if key in wanted[chip] and wanted[chip][key]!=value:raise ValueError('기능 설정 충돌: '+hex(key))
        wanted[chip].update(fields[chip])
    device_layout.structural(target['appFw.so'],target['cpapp-b.bin'])
    if photoio.present(target['cpapp-b.bin']):photoio.inspect(target['cpapp-b.bin'])
    fixed_storage=None
    if features['fixed_looks']:
        from .fixedruntime import prepare_source
        cp,image,fixed_storage=prepare_source(target,Path(args['workspace'])/'fixed-look-source',records,selected)
        composition.apply('fixed-look-source',{'cpapp-b.bin':cp},replaces=('looks-and-native-sound',))
        target.update(composition.current)
        device_layout.structural(target['appFw.so'],target['cpapp-b.bin'])
    return target,wanted,selected,files,dict(features=features,stages=composition.rows,
        fixed_creative_looks=fixed,fixed_look_storage=fixed_storage,custom_shutter_sound=custom_sound,
        menu_icon_slots=[row['slot'] for row in selected if row['document'].get('menu_icon') is not None],camera_io=False)
