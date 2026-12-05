"""Publish the four existing landscape/portrait banks from their own live baseline."""
from . import menuicons

NAMES = tuple(f'image_{group:02d}_{orientation}_IPSX.uxc'
              for orientation in ('32', '23') for group in (0, 1))


def replace(files, icons):
    if not icons:
        return dict(files)
    if any(name not in files for name in NAMES):
        raise ValueError('로컬 기준선에 가로·세로 아이콘 리소스가 누락되었습니다. 새 버전 펌웨어로 빌드한 완전한 baseline을 사용하세요')
    result = dict(files)
    for index,name in enumerate(NAMES):
        result[name]=menuicons.replace(files[name],icons,group=index%2,all_views=True)[0]
    return result
