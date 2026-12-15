// AnimeStudio.CLI 안에서 여러 게임 파일을 한꺼번에 읽어 모델 + 동작을 FBX 하나로 내보내는 시작 훅 (zzz-character-fbx-extract 스킬, 2026-11-24)
// CLI는 파일을 하나씩 따로 읽어서, 몸 메시·동작이 다른 파일에 있으면 같이 안 나온다. 그래서 CLI 자체 코드(Studio, Exporter)를
// 반사(reflection)로 불러 한 번에 읽게 한다. CLI 코드는 그대로 쓰고 고치지 않는다.
// 빌드: C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe -target:library -out:ExtractHook.dll ExtractHook.cs
// 실행 (app 폴더에서):
//   set DOTNET_ROOT=<휴대용 .NET 10>
//   set DOTNET_STARTUP_HOOKS=<이 dll 전체 경로>
//   set ZX_LIST=<읽을 .blk 경로 목록 txt (한 줄에 하나)>
//   set ZX_OUT=<출력 폴더, 없어야 함>
//   set ZX_MODEL=<내보낼 Animator 이름 정규식>
//   set ZX_CLIPS=<같이 넣을 AnimationClip 이름 정규식>
//   set ZX_DRY=1  (선택: 내보내지 않고 찾은 항목만 출력)
//   AnimeStudio.CLI.exe x x --game ZZZ      (인자는 형식만 맞추면 됨, 훅이 먼저 끝내고 종료한다)
// 게임 파일은 읽기만 한다. 출력은 ZX_OUT 안에만 쓴다.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.RegularExpressions;

internal class StartupHook {
    static Assembly Find(string name) {
        foreach (var a in AppDomain.CurrentDomain.GetAssemblies())
            if (a.GetName().Name == name) return a;
        return Assembly.Load(new AssemblyName(name));
    }

    static Type T(Assembly a, string full) {
        var t = a.GetType(full);
        if (t == null) throw new Exception("형식을 못 찾음: " + full);
        return t;
    }

    public static void Initialize() {
        string list = Environment.GetEnvironmentVariable("ZX_LIST");
        if (string.IsNullOrEmpty(list)) return;   // 변수가 없으면 원래 CLI 그대로
        int code = 0;
        try { Run(list); }
        catch (Exception ex) {
            for (Exception e = ex; e != null; e = e.InnerException)
                Console.WriteLine("[훅 오류] " + e.GetType().FullName + ": " + e.Message + "\n" + e.StackTrace);
            code = 1;
        }
        Console.Out.Flush();
        Environment.Exit(code);
    }

    static string Need(string key) {
        string v = Environment.GetEnvironmentVariable(key);
        if (string.IsNullOrEmpty(v)) throw new Exception("환경 변수가 비어 있음: " + key);
        return v;
    }

    static void Run(string list) {
        bool dry = Environment.GetEnvironmentVariable("ZX_DRY") == "1";
        string outDir = dry ? Environment.GetEnvironmentVariable("ZX_OUT") : Need("ZX_OUT");
        var modelRx = new Regex(Need("ZX_MODEL"));
        var clipRx = new Regex(Need("ZX_CLIPS"));
        if (!dry && Directory.Exists(outDir) && Directory.EnumerateFileSystemEntries(outDir).Any())
            throw new Exception("출력 폴더가 비어 있지 않아 덮어쓰지 않습니다: " + outDir);

        var files = File.ReadAllLines(list).Select(s => s.Trim()).Where(s => s.Length > 0).ToArray();
        foreach (var f in files) if (!File.Exists(f)) throw new Exception("파일 없음: " + f);

        var core = Find("AnimeStudio");
        var cli = Find("AnimeStudio.CLI");
        var studio = T(cli, "AnimeStudio.CLI.Studio");
        var exporter = T(cli, "AnimeStudio.CLI.Exporter");
        var itemT = T(cli, "AnimeStudio.CLI.AssetItem");
        var gm = T(core, "AnimeStudio.GameManager");
        var classId = T(core, "AnimeStudio.ClassIDType");

        // 로그를 콘솔로
        var loggerT = T(core, "AnimeStudio.Logger");
        var consoleLoggerT = cli.GetTypes().FirstOrDefault(t => t.Name == "ConsoleLogger");
        if (consoleLoggerT != null) {
            var fDef = loggerT.GetField("Default", BindingFlags.Public | BindingFlags.Static);
            var pDef = loggerT.GetProperty("Default", BindingFlags.Public | BindingFlags.Static);
            var inst = Activator.CreateInstance(consoleLoggerT, true);
            if (fDef != null) fDef.SetValue(null, inst); else if (pDef != null) pDef.SetValue(null, inst, null);
        }

        var game = gm.GetMethod("GetGame", new[] { typeof(string) }).Invoke(null, new object[] { "ZZZ" });
        if (game == null) throw new Exception("ZZZ 게임 설정을 못 찾음");
        studio.GetField("Game", BindingFlags.Public | BindingFlags.Static).SetValue(null, game);
        var am = studio.GetField("assetsManager", BindingFlags.Public | BindingFlags.Static).GetValue(null);
        SetMember(am, "Game", game);

        Console.WriteLine("[훅] 파일 " + files.Length + "개를 한꺼번에 읽습니다");
        var load = am.GetType().GetMethods().First(m => m.Name == "LoadFiles" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(string[]));
        load.Invoke(am, new object[] { files });

        // CLI의 BuildAssetData로 내보낼 항목 목록을 만든다 (이름 필터: 모델 또는 동작)
        var build = studio.GetMethod("BuildAssetData", BindingFlags.Public | BindingFlags.Static);
        var noTypes = Array.CreateInstance(classId, 0);
        var names = new Regex[] { modelRx, clipRx };
        var args = new object[] { noTypes, names, new Regex[0], 0 };
        build.Invoke(null, args);
        var exportable = (IList)studio.GetField("exportableAssets", BindingFlags.Public | BindingFlags.Static).GetValue(null);

        var fText = itemT.GetField("Text"); var fType = itemT.GetField("Type");
        // 같은 이름의 Animator가 여러 개일 수 있다 (예: Robin_Model은 연출용 사본이 동작 파일 안에도 있다).
        // 뼈대 정보(Avatar)가 없는 사본은 내보내다 실패하니, 실패하면 다음 후보로 넘어간다.
        var animators = new List<object>();
        var clips = (IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(itemT));
        // 같은 이름의 동작이 여러 파일에 있을 수 있다 (예: 처형 동작의 게임플레이용과 연출(컷신)용).
        // 예전에는 먼저 찾은 하나만 남겨 연출용이 뽑히기도 했다. 이제 모두 내보낸다:
        // 바인딩이 가장 적은 것(게임플레이용)이 원래 이름, 나머지는 이름 뒤에 _CS2, _CS3 …을 붙인다 (메모리 안에서만 바꾼다).
        var byName = new Dictionary<string, List<object>>();
        var order = new List<string>();
        foreach (var it in exportable) {
            string text = (string)fText.GetValue(it); string type = fType.GetValue(it).ToString();
            if (type == "Animator" && modelRx.IsMatch(text)) {
                animators.Add(it);
                Console.WriteLine("[훅] 모델 후보 " + animators.Count + ": " + text + " (" + SourceName(it) + ")");
            } else if (type == "AnimationClip" && clipRx.IsMatch(text)) {
                if (!byName.ContainsKey(text)) { byName[text] = new List<object>(); order.Add(text); }
                byName[text].Add(it);
            }
        }
        foreach (var text in order) {
            var same = byName[text].OrderBy(BindingCount).ToList();
            clips.Add(same[0]);
            for (int k = 1; k < same.Count; k++) {
                string alt = text + "_CS" + (k + 1);
                RenameClip(same[k], fText, alt);
                clips.Add(same[k]);
                Console.WriteLine("[훅] 같은 이름 동작: " + text + " → " + alt + " (" + SourceName(same[k]) + ", 바인딩 " + BindingCount(same[k]) + "개, 원래 이름은 " + SourceName(same[0]) + " 바인딩 " + BindingCount(same[0]) + "개)");
            }
        }
        Console.WriteLine("[훅] 동작 " + clips.Count + "개");
        foreach (var it in clips) Console.WriteLine("    " + fText.GetValue(it));
        if (animators.Count == 0) throw new Exception("모델(Animator)을 못 찾음");
        if (dry) { Console.WriteLine("[훅] 확인만 하고 끝냄 (ZX_DRY=1)"); return; }

        // ZX_PREFER=a.blk|b.blk: 모델 파일(plan의 model_blks)에서 나온 후보를 앞으로 (동작 파일 안의 연출용 사본은 재질이 엉뚱하다)
        string prefer = Environment.GetEnvironmentVariable("ZX_PREFER");
        if (!string.IsNullOrEmpty(prefer)) {
            var want = new HashSet<string>(prefer.Split('|'), StringComparer.OrdinalIgnoreCase);
            animators = animators.Where(a => want.Contains(SourceName(a))).Concat(animators.Where(a => !want.Contains(SourceName(a)))).ToList();
            Console.WriteLine("[훅] 모델 파일 후보를 먼저: " + string.Join(", ", animators.Select(SourceName)));
        }
        var exp = exporter.GetMethod("ExportAnimator", BindingFlags.Public | BindingFlags.Static);
        // ZX_PICK=n: n번째 후보만 내보낸다 (재질이 엉뚱하게 붙은 후보를 피해 다시 뽑을 때)
        int pick;
        string pickText = Environment.GetEnvironmentVariable("ZX_PICK");
        if (!string.IsNullOrEmpty(pickText) && int.TryParse(pickText, out pick)) {
            if (pick < 1 || pick > animators.Count) throw new Exception("ZX_PICK 범위 밖: " + pick + " (후보 " + animators.Count + "개)");
            animators = new List<object> { animators[pick - 1] };
            Console.WriteLine("[훅] 후보 " + pick + "만 씁니다");
        }
        for (int i = 0; i < animators.Count; i++) {
            Directory.CreateDirectory(outDir);
            try {
                var ok = exp.Invoke(null, new object[] { animators[i], outDir, clips });
                Console.WriteLine("[훅] 내보내기 결과 (후보 " + (i + 1) + "): " + ok);
                return;
            } catch (TargetInvocationException ex) {
                var e = ex.InnerException ?? ex;
                if (i == animators.Count - 1) throw;
                Console.WriteLine("[훅] 후보 " + (i + 1) + " 실패, 다음 후보로: " + e.Message);
                Directory.Delete(outDir, true);   // 방금 이 훅이 만든 (처음엔 비어 있던) 출력 폴더만 비운다
            }
        }
    }

    // 동작 클립의 바인딩 수 (못 읽으면 아주 큰 값: 뒤로 보낸다)
    static int BindingCount(object item) {
        try { return ((ICollection)Get(Get(Get(item, "Asset"), "m_ClipBindingConstant"), "genericBindings")).Count; }
        catch { return int.MaxValue; }
    }

    // 내보낼 때 쓰는 이름을 메모리 안에서만 바꾼다 (게임 파일은 건드리지 않음)
    static void RenameClip(object item, FieldInfo fText, string name) {
        object asset = Get(item, "Asset");
        var f = asset.GetType().GetField("m_Name", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
        if (f == null) throw new Exception("AnimationClip.m_Name을 못 찾음");
        f.SetValue(asset, name);
        fText.SetValue(item, name);
    }

    // 항목이 들어 있던 게임 파일 이름 (못 읽으면 "?")
    static string SourceName(object item) {
        try {
            object asset = Get(item, "Asset");
            object file = Get(asset, "assetsFile");
            object name = Get(file, "originalPath") ?? Get(file, "fullName") ?? Get(file, "fileName");
            return name == null ? "?" : Path.GetFileName(name.ToString().Split('|')[0]);
        } catch { return "?"; }
    }

    static object Get(object o, string name) {
        if (o == null) return null;
        var t = o.GetType();
        var f = t.GetField(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
        if (f != null) return f.GetValue(o);
        var p = t.GetProperty(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
        return p != null ? p.GetValue(o, null) : null;
    }

    static void SetMember(object o, string name, object v) {
        var f = o.GetType().GetField(name, BindingFlags.Public | BindingFlags.Instance);
        if (f != null) { f.SetValue(o, v); return; }
        var p = o.GetType().GetProperty(name, BindingFlags.Public | BindingFlags.Instance);
        if (p != null) { p.SetValue(o, v, null); return; }
        throw new Exception("멤버 없음: " + name);
    }
}
