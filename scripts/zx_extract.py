# plan.json대로 게임 파일 사본을 모아 FBX를 뽑는다: 모델만(model\) / 모델 + 몸 동작 전체(anim\)
#   python -X utf8 zx_extract.py <코드명> [--clips <동작 이름 정규식>] [--with-facial] [--model-only] [--out <폴더 이름>]
#   --clips는 "_Ani_" 다음 동작 이름의 앞부분에 맞춘다. 예: --clips "Idle_Loop|Attack_Normal_01"
# 게임 폴더는 읽기만 한다(필요한 .blk만 characters\<코드명>\input에 복사, 게임 업데이트로 바뀐 파일은 새로 복사).
# 출력 폴더가 이미 있으면 덮어쓰지 않고 건너뛴다.
import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from zx_common import (NO_TEXMAP, build_hook, cfg, char_dir, copy_if_changed, game_version, has_path, hook_env,  # noqa: E402
                       load_map, load_plan, load_texmap, make_blend, material_blks, material_regex,
                       material_textures, run_cli, texmap_file)

NO_CLIPS = r"^ZX_NO_CLIP_MATCHES$"   # 모델만 뽑을 때: 어떤 동작 이름에도 안 맞는 정규식


def clip_regex(plan, names=None, facial=False):
    """훅에 넘길 동작 이름 정규식. 항상 이 모델의 동작(<모델>_Ani_...)만 잡는다.
    같은 게임 파일에 다른 모습(Pheony_Illness 등)의 같은 이름 동작이 섞여 있어서, 앞부분을 고정해야 한다.
    names: '_Ani_' 다음 동작 이름의 앞부분에 맞출 정규식 (예: 'Idle_Loop|Attack_Normal_01'). 없으면 몸 동작 전체."""
    pre = "^" + re.escape(plan["model_animator"][:-len("_Model")]) + "_Ani_"
    if names:
        return pre + "(?:" + names + ")"
    return pre + ("" if facial else "(?!.*Facial)")


def material_prefixes(plan):
    """재질 이름(MAT_<접두어>_...)의 접두어 후보: 코드명과 메시 이름의 앞부분 (니콜은 코드명 Nostradamus, 메시 NuoCha_*)"""
    pre = {plan["code"]}
    for m in plan.get("meshes", []):
        parts = m.split("_")
        if parts[0] != "SeparateMesh" and len(parts) > 1:
            pre.add(parts[0])
    return pre


_MAT_CACHE = {}


def material_texture_blks(plan, c):
    """이 캐릭터 재질·텍스처가 든 .blk 목록. 빠지면 AnimeStudio가 메시 재질 칸을 엉뚱한 재질로 채운다
    (피닉스 몸에 MAT_Pheony_Body 대신 머리카락 재질, 텍스처 PNG도 몇 장만). 재질·텍스처 지도가 없으면 빈 목록."""
    key = (plan["code"], tuple(sorted(material_prefixes(plan))))
    if key in _MAT_CACHE:
        return _MAT_CACHE[key]
    tm = load_texmap(c)
    if tm is None:
        print("주의: " + NO_TEXMAP.format(texmap_file(c)))
        _MAT_CACHE[key] = []
        return []
    base = char_dir(plan["code"])
    src = Path(c["game_blocks"])
    rx = material_regex(material_prefixes(plan))
    mat = sorted(b for b in material_blks(tm, rx) if (src / b).exists())
    inp = base / "input"
    inp.mkdir(parents=True, exist_ok=True)
    for b in mat:
        copy_if_changed(src / b, inp / b)
    tex = set()
    if mat:
        _, need, unresolved = material_textures(tm, [inp / b for b in mat], base / "mat_work", rx, base / "log_material.txt")
        shutil.rmtree(base / "mat_work", ignore_errors=True)
        tex = {b for bs in need.values() for b in bs if (src / b).exists()} - set(mat)
        print(f"재질 .blk {len(mat)}개, 텍스처 .blk {len(tex)}개를 함께 넣습니다"
              + (f" (지도에 없는 텍스처 {len(unresolved)}개)" if unresolved else ""))
    else:
        print(f"주의: 지도에서 {', '.join(sorted(material_prefixes(plan)))} 재질을 못 찾았습니다. 메시 재질 칸이 틀릴 수 있습니다.")
    _MAT_CACHE[key] = sorted(set(mat) | tex)
    return _MAT_CACHE[key]


def gather_input(plan, model_only, c):
    """필요한 게임 파일을 input\\에 모으고 목록 파일을 쓴다 (모델·메시 + 재질·텍스처 + 동작)."""
    base = char_dir(plan["code"])
    blks = sorted(set(plan["model_blks"] + plan["mesh_blks"] + ([] if model_only else plan["clip_blks"]))
                  | set(material_texture_blks(plan, c)))
    src = Path(c["game_blocks"])
    missing = [b for b in blks if not (src / b).exists()]
    if missing:
        raise SystemExit(f"게임 폴더에 없는 파일 {len(missing)}개 (예: {missing[0]}). 게임이 업데이트됐다면 지도와 plan을 다시 만드세요 "
                         "(zx_build_map.py → zx_find.py).")
    inp = base / "input"
    inp.mkdir(parents=True, exist_ok=True)
    fresh = sum(copy_if_changed(src / b, inp / b) for b in blks)
    lst = base / "input_list.txt"
    lst.write_text("\n".join(str(inp / b) for b in blks), encoding="utf-8")
    mb = sum((inp / b).stat().st_size for b in blks) / 1e6
    print(f"게임 파일 {len(blks)}개 ({mb:.0f} MB), 이번에 복사 {fresh}개")
    return blks, lst


def weapon_models(plan):
    """같은 캐릭터의 무기 모델 코드 (예: Pheony_Weapon). 스킨의 무기(Robin_Cosmic_Weapon처럼 다른 모델 코드로 시작)는 뺀다."""
    others = plan.get("other_models_same_code_prefix", [])
    skins = [o for o in others if not o.endswith("_Weapon")]
    return [m for m in others if m.endswith("_Weapon") and not any(m.startswith(s + "_") for s in skins)]


def export_weapons(plan, c, clip_rx, outname="anim"):
    """무기 모델에 캐릭터 몸 동작을 입혀 <캐릭터>\\<동작 폴더>_weapon\\에 뽑는다 (anim → anim_weapon).
    무기 모델은 캐릭터와 같은 이름의 팔 뼈 사슬(Bip001 → … → Hand)과 무기 뼈를 갖고 있고,
    캐릭터 동작 클립 안에 무기 뼈 움직임이 함께 들어 있다. 그래서 같은 클립을 입히면 손에 쥔 채로 움직인다.
    돌려주는 값: 무기 FBX 경로 목록 (이미 뽑아 둔 것 포함)"""
    import zx_find
    fbx = []
    for w in weapon_models(plan):
        r = zx_find.find(w, w)
        if not r.get("found"):
            continue
        combo = dict(r["plan"], code=plan["code"], clip_blks=plan["clip_blks"])
        wout = f"{outname}_weapon" if len(weapon_models(plan)) == 1 else f"{outname}_{w}"
        _, lst = gather_input(combo, False, c)
        export(combo, c, lst, wout, clip_rx)
        fbx += sorted((char_dir(plan["code"]) / wout).glob("*.fbx"))
    return fbx


def export(plan, c, lst, outname, clip_rx, blend=False, extras=()):
    """훅으로 모델(+동작)을 FBX로 내보낸다. 출력 폴더가 이미 차 있으면 건너뛰고 None.
    blend=True이고 Blender가 설정돼 있으면 FBX 옆에 바로 쓸 수 있는 .blend도 만든다(extras: 같이 넣을 무기 FBX)."""
    base = char_dir(plan["code"])
    out = base / outname
    if out.exists() and any(out.iterdir()):
        print(f"이미 있어서 건너뜀(덮어쓰지 않음): {out}")
        return None
    t0 = time.time()
    log = base / f"log_{outname}.txt"
    code, text = run_cli(["x", "x", "--game", "ZZZ"], env_extra=hook_env(c, lst, out, plan["model_animator"], clip_rx, plan.get("model_blks", ())), log=log)
    fbx = sorted(out.glob("*.fbx")) if out.exists() else []
    hook = [ln for ln in text.splitlines() if ln.startswith("[훅") or "SeparateMesh attached" in ln]
    clips = next((int(m.group(1)) for ln in hook for m in [re.match(r"\[훅\] 동작 (\d+)개", ln)] if m), None)
    if code != 0 or not fbx:
        raise SystemExit(f"{outname} 내보내기 실패 (종료 코드 {code}). 로그: {log}")
    r = {"seconds": round(time.time() - t0), "clips": clips, "fbx": [str(f) for f in fbx],
         "fbx_mb": [round(f.stat().st_size / 1e6, 1) for f in fbx]}
    print(f"{outname}: FBX {len(fbx)}개 ({', '.join(f'{m} MB' for m in r['fbx_mb'])}), 동작 {clips if clips is not None else '?'}개, {r['seconds']}초")
    if blend:
        if has_path(c, "blender"):
            print(f"{outname}: Blender 파일 만드는 중 (실제 크기, 60 fps, 동작 이름표)...")
            r["blend"] = [str(make_blend(f, base / f"log_{outname}_blend.txt", extras)) for f in fbx]
            print(f"{outname}: {', '.join(Path(b).name for b in r['blend'])}")
        else:
            print("Blender가 설정돼 있지 않아 .blend는 건너뜀 (FBX는 그대로 쓸 수 있음)")
    return r


def fbx_node_names(fbx):
    """바이너리 FBX의 노드(Model) 이름들"""
    return {m.decode("ascii") for m in re.findall(rb"([A-Za-z][\w.]*)\x00\x01Model", Path(fbx).read_bytes())}


def find_meshes_in_hierarchy(plan, c):
    """메시 이름이 코드명과 다를 때(니콜 = Nostradamus → NuoCha_*): 모델 계층만 한 번 뽑아
    부품 이름을 읽고, 같은 이름의 메시를 지도에서 찾아 plan에 넣는다(plan.json도 고친다)."""
    import shutil
    import zx_find
    probe = char_dir(plan["code"]) / "model_probe"
    shutil.rmtree(probe, ignore_errors=True)
    _, lst = gather_input(plan, True, c)
    print("메시 이름이 코드명과 달라서 모델 계층에서 부품 이름을 읽습니다...")
    export(plan, c, lst, probe.name, NO_CLIPS)
    names = set().union(*(fbx_node_names(f) for f in probe.glob("*.fbx")))
    shutil.rmtree(probe, ignore_errors=True)
    zx_find.set_meshes(plan, zx_find.meshes_named(load_map(), names))
    if plan["meshes"]:
        print(f"메시 {len(plan['meshes'])}개 찾음 (예: {plan['meshes'][0]})")
        (char_dir(plan["code"]) / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return plan


def main():
    ap = argparse.ArgumentParser(description="plan.json대로 모델·동작 FBX를 뽑는다")
    ap.add_argument("code", help="게임 속 코드명 (zx_find.py 결과)")
    ap.add_argument("--clips", help="동작 이름(_Ani_ 다음) 앞부분 정규식, 예: 'Idle_Loop|Attack_Normal_01' (기본: 얼굴 동작을 뺀 몸 동작 전체)")
    ap.add_argument("--with-facial", action="store_true", help="얼굴 동작도 넣는다")
    ap.add_argument("--model-only", action="store_true", help="모델만 뽑는다")
    ap.add_argument("--out", default="anim", help="동작 FBX 출력 폴더 이름 (기본 anim)")
    ap.add_argument("--no-blend", action="store_true", help="바로 쓰는 .blend를 만들지 않는다 (기본: Blender가 있으면 만든다)")
    ap.add_argument("--no-weapon", action="store_true", help="무기를 뽑지 않는다 (기본: 무기 모델이 있으면 같은 동작으로 함께 뽑아 .blend에 넣는다)")
    a = ap.parse_args()
    c = cfg()
    err = build_hook(c["hook_dll"])   # 새 버전을 받은 뒤 setup을 안 돌렸어도 훅을 맞춘다
    if err:
        raise SystemExit(err)
    plan = load_plan(a.code)
    gv = game_version()
    if plan.get("game_version") and gv and plan["game_version"] != gv:
        print(f"주의: plan은 게임 {plan['game_version']} 때 만든 것입니다 (지금 {gv}). 실패하면 지도와 plan을 다시 만드세요.")
    if not plan.get("meshes"):
        plan = find_meshes_in_hierarchy(plan, c)
    if not plan.get("meshes"):
        raise SystemExit(f"{a.code}: 이 모델의 메시를 지도에서 못 찾았습니다. 몸이 다른 모델 안에 든 NPC·변신 형태일 수 있습니다 "
                         "(예: SeedSr는 Seed 모델 안에 있음). 다른 후보 이름으로 해 보세요.")
    clip_rx = clip_regex(plan, a.clips, a.with_facial)
    rx = re.compile(clip_rx)   # 잘못된 정규식이면 여기서 바로 알린다
    # 미리 확인은 몸 동작 목록으로만 할 수 있다 (plan에 얼굴 동작 이름은 없음) → --with-facial이면 건너뛴다
    if a.clips and not a.model_only and not a.with_facial and plan.get("body_clips") \
            and not any(rx.match(n) for n in plan["body_clips"]):
        names = [n.split("_Ani_", 1)[1] for n in plan["body_clips"]]
        raise SystemExit(f"--clips '{a.clips}'에 맞는 동작이 없습니다. 이 캐릭터의 동작 예: {', '.join(names[:8])} …")
    weapons = []
    if not a.model_only and not a.no_weapon and weapon_models(plan):
        print(f"무기({', '.join(weapon_models(plan))})를 같은 동작으로 함께 뽑습니다 (빼려면 --no-weapon)")
        weapons = export_weapons(plan, c, clip_rx, a.out)
    blks, lst = gather_input(plan, a.model_only, c)
    rep = {"code": a.code, "game_version": gv, "clips_regex": clip_rx, "blks": blks,
           "model": export(plan, c, lst, "model", NO_CLIPS, blend=not a.no_blend),
           "weapon_fbx": [str(f) for f in weapons]}
    if not a.model_only:
        rep[a.out] = export(plan, c, lst, a.out, clip_rx, blend=not a.no_blend, extras=weapons)
    (char_dir(a.code) / "extract_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
