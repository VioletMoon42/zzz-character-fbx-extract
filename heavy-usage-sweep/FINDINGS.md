# bugs sweep — heavy-usage

Accumulated across passes. Deduped by file+line+claim.

## pass 2026-12-06 (+7)
- **medium** `scripts/zx_map_dump.py:353`: 가장 가까운 정점 짝짓기에서 다른 메시에 맞은 정점의 번호(local[ii])를 대표 메시 G의 번호로 그대로 읽는다 — owner[ii]가 mk가 아닌 정점은 G['ww'][g]·G['wi'][g]가 엉뚱한 정점의 웨이트가 되어 팔레트 투표·검산이 틀어지고, 그 메시가 mk보다 크면 IndexError로 멈춘다. other_mesh_hits로 세기만 하고 거르지 않음 (예: Body 100정점 + Small 10정점, Small#5에 맞은 덤프 정점이 Body#5로 읽힘)
- **medium** `scripts/zx_make_blend_blender.py:477`: 무기 FBX(extras)는 동작이 2개 이상일 때만 .blend에 넣는다 — --clips로 동작 하나만 뽑으면 zx_extract가 무기를 따로 뽑고 '함께 넣는다'고 안내하지만, 동작이 1개인 elif 분기에서는 add_extra를 부르지 않아 .blend에 무기가 빠진다. 그 분기에도 이름표가 있어서 add_extra는 그대로 동작할 수 있다
- **medium** `blender_addon/zzz_character_fbx_tools.py:359`: 게임 캐릭터 불러오기가 scene.objects 전부를 보이는 새 컬렉션 하나에 넣고 원래 장면을 지워, 숨겨 둔 앞머리 그림자 메시·보조 뼈대가 다시 보인다 — zx_make_blend가 '보조 메시(앞머리 그림자)'·'보조 뼈대' 컬렉션을 hide_viewport로 꺼 두지만, 불러오기는 그 하위 컬렉션 구조를 버리고 모든 오브젝트를 coll에 링크한다. 앞머리 얼룩·겹친 보조 뼈대가 그대로 보이고 무기 묶음도 사라진다. 또 이 오브젝트들이 모두 TAG를 받아 bind의 게임 몸(body) 점·웨이트 옮기기 원본에 무기·그림자 메시가 섞인다
- **low** `scripts/zx.py:324`: dump 메뉴에서 덤프 폴더 이름을 비워 두면 성공해도 실패로 보고한다 — 후보가 없을 때 기본값이 ''라 folder=''가 되고, zx_map_dump는 plan의 input_name 폴더를 쓰지만 zx.py는 dump_map/''(=dump_map)에서 dump_map_report.json을 찾는다 → 못 찾아 출력만 찍고 1을 돌려준다
- **low** `scripts/zx_extract.py:201`: --with-facial과 함께 얼굴 동작만 --clips로 고르면 '맞는 동작이 없다'며 멈춘다 — 미리 확인을 body_clips(Facial 제외 목록)에만 대 보기 때문에, 예: --clips 'Facial' --with-facial 은 정규식이 실제 얼굴 동작에 맞아도 거절된다
- **low** `scripts/zx.py:362`: blend 명령의 무기 폴더 찾기가 다른 동작 폴더의 무기까지 집어 온다 — weapons_for('anim')은 'anim_*' 중 뒤가 밑줄 하나인 *weapon 폴더를 모두 고른다. zx_extract.py --out anim_idle로 만든 anim_idle_weapon도 'idle_weapon'(밑줄 1개)이라 anim.blend에 엉뚱한 동작의 무기가 들어간다
- **low** `config.example.json:2`: 예시 설정 파일이 올바른 JSON이 아니다(역슬래시가 이스케이프되지 않음) — json.load 하면 'Invalid escape' 오류로 실패한다. config.json으로 복사해 쓰면 zx_common.cfg()가 JSONDecodeError로 멈춘다. 경로의 역슬래시를 두 개씩 쓰거나 슬래시로 바꿔야 함

## 수정 2026-12-06 (7건 모두)
- `zx_map_dump.py`: 가장 가까운 정점 짝짓기를 `nearest_in_mesh()`로 분리, 대표 메시 안에서만 다시 찾음 (단위 테스트 추가)
- `zx_make_blend_blender.py`: 동작이 1개여도 무기 FBX를 넣음 (Robin Idle_Loop 하나 + 무기로 실제 확인: 무기 오브젝트 8개, strip 5개)
- 애드온 불러오기: 하위 컬렉션(무기·앞머리 그림자·보조 뼈대)을 그대로 옮겨 꺼 둔 상태 유지, 그 오브젝트는 `zzz_fbx_extra`로 표시해 게임 몸에서 뺌 (Robin .blend로 확인)
- `zx.py dump`: 덤프 폴더를 비우면 plan의 input_name을 기본값으로
- `zx_extract.py`: `--with-facial`이면 몸 동작 목록 미리 확인을 건너뜀
- `zx.py blend`: 무기 폴더를 `<폴더>_weapon`, `<폴더>_<무기 코드>` 정확한 이름으로만 찾음
- `config.example.json`: 역슬래시를 이스케이프해 올바른 JSON으로
