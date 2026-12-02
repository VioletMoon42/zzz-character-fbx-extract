# zzz-character-fbx-extract 공용 설정·도우미
# 작업 폴더(ROOT): 환경 변수 ZX_ROOT, 없으면 사용자 폴더의 ZZZ_CharacterFBX
# 설정 파일: <ROOT>\config.json. 없으면 틀을 만들고 멈춘다. 경로를 채운 뒤 다시 돌린다 (또는 zx.py setup).
import ctypes
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(os.environ.get("ZX_ROOT", str(Path.home() / "ZZZ_CharacterFBX")))
TEMPLATE = {
    "game_blocks": r"<게임 설치 폴더>\ZenlessZoneZero Game\ZenlessZoneZero_Data\StreamingAssets\Blocks",
    "tool_app": str(ROOT / "tools" / "AnimeStudioUltimate-1.8.1" / "app"),
    "dotnet_root": str(ROOT / "tools" / "dotnet-runtime-10"),
    "hook_dll": str(ROOT / "tools" / "hook" / "ExtractHook.dll"),
    "blender": shutil.which("blender") or r"<blender.exe 경로>",
    "dump_root": r"<ZZ-Model-Importer-Assets 폴더>\PlayerCharacterData",
    "map_file": str(ROOT / "map" / "zzz_map_compact.tsv"),
}
OPTIONAL = {"blender", "dump_root"}   # 비워 둬도 되는 항목 (동작 확인·덤프 대조에만 필요)
NONE = "(없음)"


def cfg():
    p = ROOT / "config.json"
    if not p.exists():
        ROOT.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(TEMPLATE, ensure_ascii=False, indent=1), encoding="utf-8")
        raise SystemExit(f"설정 파일을 만들었습니다: {p}\n"
                         "zx.py setup을 돌리거나, <...> 부분을 내 PC 경로로 채운 뒤 다시 돌리세요.")
    c = dict(TEMPLATE)
    c.update(json.loads(p.read_text(encoding="utf-8")))
    bad = [k for k, v in c.items() if "<" in str(v) and k not in OPTIONAL]
    if bad:
        raise SystemExit(f"{p}에서 아직 안 채운 경로: {', '.join(bad)} (zx.py setup으로 채울 수 있습니다)")
    return c


def optional_path(c, key, what):
    """선택 항목(blender, dump_root) 경로를 돌려준다. 없으면 무엇에 필요한지 알려 주고 멈춘다."""
    v = c.get(key, "")
    if not v or v == NONE or "<" in v or not Path(v).exists():
        raise SystemExit(f"{what}에는 설정의 {key}가 필요합니다 (지금 값: {v or '비어 있음'}). zx.py setup을 다시 돌리세요.")
    return Path(v)


def has_path(c, key):
    """선택 항목이 채워져 있고 실제로 있는지 (멈추지 않고 참/거짓만)"""
    v = c.get(key, "")
    return bool(v) and v != NONE and "<" not in v and Path(v).exists()


def make_blend(fbx, log, extras=()):
    """FBX 옆에 바로 쓸 수 있는 .blend를 만든다 (실제 크기, 60 fps, 동작 마커). 이미 있으면 건너뛰고 그 경로를 돌려준다.
    extras: 같은 동작으로 뽑은 무기 FBX. 같은 .blend에 넣고 동작마다 같은 자리에 놓는다."""
    out = Path(fbx).with_suffix(".blend")
    if not out.exists():
        run_blender("zx_make_blend_blender.py", [fbx, out, *extras], log)
    return out


def decode_console(raw):
    """CLI 콘솔 출력 바이트를 글자로. UTF-8이 아니면 윈도우 OEM 코드 페이지(한국어 윈도우는 cp949)로 읽는다."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            cp = f"cp{ctypes.windll.kernel32.GetOEMCP()}"
        except (AttributeError, OSError):
            cp = "cp949"
        return raw.decode(cp, errors="replace")


def run_cli(args, env_extra=None, log=None):
    """AnimeStudio.CLI.exe를 휴대용 .NET 10으로 직접 실행한다 (dotnet exec로 돌리면 FBX DLL을 못 찾음).
    돌려주는 값: (종료 코드, 출력 글자). log를 주면 출력을 그 파일에도 쓴다."""
    c = cfg()
    exe = Path(c["tool_app"]) / "AnimeStudio.CLI.exe"
    if not exe.exists():
        raise SystemExit(f"AnimeStudio.CLI.exe가 없습니다: {exe} (zx.py setup을 다시 돌리세요)")
    env = dict(os.environ, DOTNET_ROOT=c["dotnet_root"])
    env.update(env_extra or {})
    r = subprocess.run([str(exe)] + [str(a) for a in args], cwd=c["tool_app"], env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = decode_console(r.stdout)
    if log:
        Path(log).write_text(text, encoding="utf-8", errors="replace")
    return r.returncode, text


CSC = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
HOOK_SRC = Path(__file__).parent / "ExtractHook.cs"


def build_hook(hook):
    """ExtractHook.dll이 없거나 ExtractHook.cs보다 오래됐으면 다시 빌드한다 (새 버전을 받은 뒤 setup을 안 돌려도 맞게).
    돌려주는 값: 오류 글 (문제없으면 None)"""
    hook = Path(hook)
    if hook.exists() and hook.stat().st_mtime >= HOOK_SRC.stat().st_mtime:
        return None
    if not CSC.exists():
        return f"훅을 빌드할 csc.exe가 없습니다: {CSC} (.NET Framework 4.x가 필요합니다)"
    hook.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(CSC), "-nologo", "-target:library", f"-out:{hook}", str(HOOK_SRC)],
                       capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not hook.exists():
        return "훅 빌드 실패:\n" + r.stdout + r.stderr
    print(f"훅을 새 버전으로 다시 빌드했습니다: {hook}")
    return None


def hook_env(c, list_file, out_dir, model_animator, clips_regex, model_blks=()):
    """ExtractHook.dll에 넘길 환경 변수. model_animator는 정확한 이름, clips_regex는 동작 이름 정규식.
    model_blks: 같은 이름 모델이 여러 파일에 있을 때 먼저 쓸 모델 파일 (동작 파일 안의 연출용 사본은 재질이 엉뚱하다)."""
    env = {"DOTNET_STARTUP_HOOKS": c["hook_dll"], "ZX_LIST": str(list_file), "ZX_OUT": str(out_dir),
           "ZX_MODEL": "^" + re.escape(model_animator) + "$", "ZX_CLIPS": clips_regex}
    if model_blks:
        env["ZX_PREFER"] = "|".join(model_blks)
    return env


def run_blender(script, args, log):
    """Blender를 배경 모드로 돌려 scripts\\<script>를 실행한다. 실패하면 로그 위치를 알려 주고 멈춘다."""
    blender = optional_path(cfg(), "blender", "Blender 작업")
    r = subprocess.run([str(blender), "-b", "--factory-startup", "--python", str(Path(__file__).parent / script),
                        "--"] + [str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    Path(log).write_text(r.stdout.decode("utf-8", errors="replace"), encoding="utf-8")
    if r.returncode != 0:
        raise SystemExit(f"Blender 실행 실패 (종료 코드 {r.returncode}). 로그: {log}")


def game_version():
    """게임 폴더 config.ini의 game_version (지도·plan이 최신인지 비교할 때 쓴다). 못 읽으면 None."""
    ini = Path(cfg()["game_blocks"]).parents[2] / "config.ini"
    if ini.exists():
        for line in ini.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("game_version="):
                return line.split("=", 1)[1].strip()
    return None


def load_map():
    """간추린 지도: 줄마다 이름\t종류\t파일(.blk 이름)"""
    p = Path(cfg()["map_file"])
    if not p.exists():
        raise SystemExit(f"검색 지도가 없습니다: {p} (zx_build_map.py 또는 zx.py map으로 먼저 만드세요)")
    rows = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 3:
                rows.append(tuple(parts))
    return rows


def texmap_file(c):
    """재질·텍스처 지도: 간추린 지도 옆의 zzz_texmap.tsv (줄마다 PathID\t이름\t종류\t.blk, 종류는 Texture2D·Shader·Material)"""
    return Path(c["map_file"]).parent / "zzz_texmap.tsv"


def load_texmap(c):
    """{(PathID, 종류): [(이름, .blk), ...]}. 지도가 없으면(재질 항목이 없던 옛 지도) None."""
    p = texmap_file(c)
    if not p.exists():
        return None
    by_id = {}
    with open(p, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 4:
                by_id.setdefault((parts[0], parts[2]), []).append((parts[1], parts[3]))
    return by_id


NO_TEXMAP = ("재질·텍스처 지도({})가 없어서 재질 .blk를 못 찾습니다. 이대로 뽑으면 메시 재질 칸이 틀릴 수 있습니다"
             "(예: 몸 일부에 머리카락 재질). 뼈대·웨이트·동작은 상관없습니다. "
             "zx_build_map.py를 다시 돌리면(약 7분) 같이 만들어집니다.")


def material_regex(prefixes):
    """MAT_<접두어>... 재질 이름 정규식. UI용(_UI)·먼 거리용(_LODn) 재질은 뺀다."""
    alt = "|".join(re.escape(p) for p in sorted(set(prefixes)))
    return re.compile(r"^MAT_(?:" + alt + r")(?:_.*)?(?<!_UI)(?<!_LOD\d)$")


def material_blks(tm, rx):
    """이름이 rx에 맞는 재질이 든 .blk들"""
    return {b for (_, typ), hits in tm.items() if typ == "Material" for n, b in hits if rx.match(n)}


def link_dir(d, files):
    """파일들을 한 폴더에 모은다(CLI는 폴더를 받는다). 같은 드라이브면 하드링크라 복사가 없다."""
    d = Path(d)
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    for f in files:
        f = Path(f)
        try:
            os.link(f, d / f.name)
        except OSError:
            shutil.copy2(f, d / f.name)
    return d


def material_textures(tm, mat_files, work, rx, log):
    """재질 .blk에서 재질 JSON을 뽑아 텍스처를 찾는다.
    AnimeStudio 재질 JSON은 다른 .blk에 있는 텍스처의 Name이 비어 있어서 지도로 채운다.
    돌려주는 값: (재질 이름 → JSON, 텍스처 이름 → 그 텍스처가 든 .blk 집합, 못 찾은 텍스처 [재질, 칸, PathID])"""
    work = Path(work)
    out = work / "mat_json"
    if out.exists():
        shutil.rmtree(out)
    code, _ = run_cli([link_dir(work / "mat_input", mat_files), out, "--game", "ZZZ",
                       "--types", "Material", "--export_type", "JSON", "--silent"], log=log)
    shutil.rmtree(work / "mat_input", ignore_errors=True)
    if code != 0:
        raise SystemExit(f"재질 JSON 추출 실패. 로그: {log}")
    mats, need, unresolved = {}, {}, []
    for jp in sorted(out.rglob("*.json")):
        if not rx.match(jp.stem):
            continue
        js = json.loads(jp.read_text(encoding="utf-8"))
        for slot, ent in js.get("m_SavedProperties", {}).get("m_TexEnvs", {}).items():
            t = ent.get("m_Texture") or {}
            if t.get("IsNull") or "m_PathID" not in t:
                continue
            hit = tm.get((str(t["m_PathID"]), "Texture2D"))
            if not hit:
                unresolved.append([jp.stem, slot, t["m_PathID"]])
                continue
            if not t.get("Name"):
                t["Name"] = hit[0][0]
            need.setdefault(t["Name"], set()).update(b for _, b in hit)
        mats[jp.stem] = js
    return mats, need, unresolved


def char_dir(code):
    return ROOT / "characters" / code


def load_plan(code):
    p = char_dir(code) / "plan.json"
    if not p.exists():
        raise SystemExit(f"{code}의 plan.json이 없습니다: {p} (먼저 zx_find.py {code}로 찾으세요)")
    return json.loads(p.read_text(encoding="utf-8"))


def copy_if_changed(src, dst):
    """게임 파일을 작업 폴더로 복사한다. 이미 있어도 크기나 수정 시각이 다르면(게임 업데이트) 새로 복사한다.
    돌려주는 값: 복사했으면 True."""
    src, dst = Path(src), Path(dst)
    s = src.stat()
    if dst.exists():
        d = dst.stat()
        if d.st_size == s.st_size and int(d.st_mtime) == int(s.st_mtime):
            return False
    shutil.copy2(src, dst)
    return True


def free_gb(path):
    p = Path(path)
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free / 1e9
