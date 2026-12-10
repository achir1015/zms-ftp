"""產生語音動態教學的語音：assets/voice/<課程>-<第幾句>.mp3

使用者要求「真人語音、不要機器人聲」→ 用 IndexTTS-2.5（Hugging Face 上 IndexTeam 官方免費 Space，
零樣本聲音複製）照著一段「真人錄音樣本」的聲音唸，台灣口音、語氣自然。
真人樣本用「小柯機器人台灣語音 MP3 工具」公開的 young_female（年輕女聲）。

課程內容讀 js/lessons.js（和畫面共用同一份）。已存在且內容沒變的句子會略過。

Hugging Face 免費 GPU 沒登入每個網路只能唸 3～4 句，所以需要「自己的」免費權杖（Read 權限即可）：
  * 環境變數 HF_TOKEN，或
  * 專案 data/hf_token.txt（data/ 不會進 git，權杖不會上傳）
用法：python tools/make_voice.py   （需要網路；另需 ffmpeg 轉成 mp3）
"""
import hashlib
import json
import os
import random
import re
import shutil
import string
import subprocess
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "assets", "voice")
MANIFEST = os.path.join(OUT, "manifest.json")
SPACE = "https://indexteam-indextts-2-5-demo.hf.space"
VOICE_ID = "young_female"
VOICE_URL = "https://achir1015.github.io/xiaoke-tts/voices/%s.mp3" % VOICE_ID
UA = "zms-ftp/1.0 (voice tutorial builder)"


def token():
    t = os.environ.get("HF_TOKEN", "").strip()
    p = os.path.join(HERE, "data", "hf_token.txt")
    if not t and os.path.isfile(p):
        t = open(p, encoding="utf-8").read().strip()
    return t


def headers(extra=None):
    h = {"User-Agent": UA}
    t = token()
    if t:
        h["x-hf-authorization"] = "Bearer " + t        # IndexTTS Space 要放這個標頭（放 Authorization 會失敗）
    h.update(extra or {})
    return h


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers()), timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def lessons():
    src = open(os.path.join(HERE, "js", "lessons.js"), encoding="utf-8").read()
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)                      # 先去註解（註解裡有方括號）
    body = src[src.index("["):src.rindex("]") + 1]
    body = re.sub(r"([{,]\s*)([A-Za-z_]\w*)\s*:", r'\1"\2":', body)      # 物件鍵加引號
    body = body.replace("'", '"')
    body = re.sub(r",\s*([\]}])", r"\1", body)                          # 去掉結尾逗號
    return json.loads(body)


_fn = None


def fn_index():
    global _fn
    if _fn is None:
        c = get_json(SPACE + "/config")
        _fn = next(d["id"] for d in c["dependencies"] if d.get("api_name") == "gen_single")
    return _fn


def synth(text):
    """呼叫 IndexTTS-2.5：回傳音檔的位元組（wav）。"""
    voice = {"path": VOICE_URL, "url": VOICE_URL, "orig_name": VOICE_ID + ".mp3", "meta": {"_type": "gradio.FileData"}}
    vec = [0] * 8
    sampling = [True, 0.8, 30, 0.8, 0, 3, 10, 1500]
    data = ["Same as the voice reference", voice, text, "ZH", None, 0.65] + vec + ["", False, 120, 1 / 1.05] + sampling
    session = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(11))
    body = json.dumps({"data": data, "fn_index": fn_index(), "session_hash": session, "event_data": None,
                       "trigger_id": None}).encode("utf-8")
    req = urllib.request.Request(SPACE + "/gradio_api/queue/join", data=body,
                                 headers=headers({"Content-Type": "application/json"}))
    urllib.request.urlopen(req, timeout=60).read()
    req = urllib.request.Request(SPACE + "/gradio_api/queue/data?session_hash=" + session, headers=headers())
    result = None
    with urllib.request.urlopen(req, timeout=300) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            try:
                msg = json.loads(line[5:])
            except ValueError:
                continue
            if msg.get("msg") == "process_completed":
                result = msg
                break
    if not result:
        raise RuntimeError("雲端引擎中斷連線")
    if not result.get("success"):
        err = (result.get("output") or {}).get("error") or result.get("title") or "未知錯誤"
        raise RuntimeError(str(err))
    out = result["output"]["data"][0]
    v = out.get("value") if isinstance(out, dict) and isinstance(out.get("value"), dict) else out
    url = v.get("url") or (SPACE + "/gradio_api/file=" + v["path"])
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers()), timeout=120) as r:
        return r.read()


def ffmpeg():
    for p in (shutil.which("ffmpeg"), r"E:\家庭相簿編輯工具\zms-album\packaging\ffmpeg\ffmpeg.exe"):
        if p and os.path.isfile(p):
            return p
    raise SystemExit("找不到 ffmpeg（要把語音轉成 mp3）")


def to_mp3(wav_bytes, path):
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.write(wav_bytes)
    tmp.close()
    try:
        # 去掉頭尾靜音、音量標準化，轉成 64kbps 單聲道 mp3（每句約 50～100 KB）
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", tmp.name, "-af",
                        "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
                        "silenceremove=start_periods=1:start_threshold=-45dB,areverse,loudnorm=I=-16",
                        "-ac", "1", "-ar", "24000", "-b:a", "64k", path], check=True)
    finally:
        os.remove(tmp.name)


def main():
    if not token():
        raise SystemExit("需要 Hugging Face 權杖：設定環境變數 HF_TOKEN，或把權杖存成 data/hf_token.txt（不會進 git）")
    os.makedirs(OUT, exist_ok=True)
    done = json.load(open(MANIFEST, encoding="utf-8")) if os.path.isfile(MANIFEST) else {}
    n = 0
    for L in lessons():
        for i, st in enumerate(L["steps"]):
            key = "%s-%d" % (L["id"], i + 1)
            text = st["say"]
            h = hashlib.sha1(("indextts2.5:" + VOICE_ID + text).encode("utf-8")).hexdigest()
            path = os.path.join(OUT, key + ".mp3")
            if done.get(key) == h and os.path.isfile(path):
                continue
            for k in range(5):
                try:
                    to_mp3(synth(text), path)
                    # IndexTTS 偶爾會「念個不停」（48 字變成 43 秒）→ 每個字超過 0.4 秒就當作失敗重做
                    dur = float(subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries",
                                                "format=duration", "-of", "csv=p=0", path],
                                               capture_output=True, text=True).stdout or 0)
                    if dur > max(4.0, len(text) * 0.4):
                        os.remove(path)
                        raise RuntimeError("語音長度異常（%.1f 秒），重新產生" % dur)
                    break
                except Exception as e:                    # 雲端偶爾排隊太久或暫時錯誤，稍等再試
                    print("retry", key, e)
                    if re.search(r"quota|exceeded|runs limit", str(e), re.I):
                        raise SystemExit("免費 GPU 額度用完了（權杖可能沒設好，或今天已用完），請稍後再執行，已完成的句子會保留")
                    time.sleep(5 + k * 5)
            else:
                raise SystemExit("語音產生失敗：" + key)
            done[key] = h
            json.dump(done, open(MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            n += 1
            print("ok", key, os.path.getsize(path))
    print("新產生", n, "句")


if __name__ == "__main__":
    main()
