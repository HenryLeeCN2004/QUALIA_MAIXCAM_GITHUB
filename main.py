from maix import camera, display, app, time, image, touchscreen, audio, uart, pinmap, err
import requests
import base64
import json
import re
import os


try:
    from config import QWEN_API_KEY
except Exception:
    QWEN_API_KEY = ""

QWEN_CHAT_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
VISION_MODEL = "qwen-vl-plus"
ASR_MODEL = "qwen3-asr-flash"

CAM_W = 640
CAM_H = 480
AUDIO_PATH = "/root/qualia_whisper.wav"

POETS = [
    "Matsuo Basho",
    "Sylvia Plath",
    "Walt Whitman",
    "William Shakespeare",
    "Li Bai"
]

LOCATION_TEXT = "Guangzhou Academy of Fine Arts, University Town Campus"


# ================= DP-628 THERMAL PRINTER =================
# Hardware wiring:
# MaixCAM side 6Pin TX  -> DP-628 TTL RX
# MaixCAM side 6Pin GND -> DP-628 TTL GND
# DP-628 is powered separately through USB-C. Do NOT connect VBUS/VH.
_PRINTER = None
_PRINTER_READY = False


def normalize_ascii(text):
    text = str(text)
    replacements = {
        "—": "-",
        "–": "-",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "…": "...",
        "：": ":",
        "，": ",",
        "。": ".",
        "；": ";",
        "！": "!",
        "？": "?",
        "（": "(",
        "）": ")",
        "《": "<",
        "》": ">",
    }

    for k, v in replacements.items():
        text = text.replace(k, v)

    return text


def init_dp628():
    global _PRINTER
    global _PRINTER_READY

    if _PRINTER is not None:
        return _PRINTER

    try:
        # Side 6Pin UART0 on MaixCAM:
        # A16 = UART0_TX
        # A17 = UART0_RX
        err.check_raise(pinmap.set_pin_function("A16", "UART0_TX"), "set A16 UART0_TX failed")
        err.check_raise(pinmap.set_pin_function("A17", "UART0_RX"), "set A17 UART0_RX failed")

        # DP-628 default baudrate is 9600.
        _PRINTER = uart.UART("/dev/ttyS0", 9600)
        _PRINTER_READY = True
        print("DP-628 printer ready on UART0 /dev/ttyS0 @ 9600.")
        return _PRINTER

    except Exception as e:
        _PRINTER_READY = False
        print("DP-628 printer init failed:", e)
        return None


def dp628_write(data, delay_ms=120):
    p = init_dp628()
    if p is None:
        return False

    try:
        p.write(data)
        time.sleep_ms(delay_ms)
        return True
    except Exception as e:
        print("DP-628 write failed:", e)
        return False


def dp628_cmd(*values):
    return dp628_write(bytes(values), 80)


def dp628_init_page():
    dp628_cmd(0x1B, 0x40)        # ESC @, initialize printer
    time.sleep_ms(120)
    dp628_cmd(0x1D, 0x21, 0x00)  # normal font size
    time.sleep_ms(80)


def dp628_center():
    dp628_cmd(0x1B, 0x61, 0x01)


def dp628_left():
    dp628_cmd(0x1B, 0x61, 0x00)


def dp628_line(text=""):
    text = normalize_ascii(text)
    text = text.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")

    for line in text.split("\n"):
        data = (line + "\r\n").encode("ascii", errors="ignore")
        dp628_write(data, 120)


def dp628_feed(lines=4):
    dp628_write(("\r\n" * lines).encode("ascii"), 120)


def wrap_english(text, width=30):
    text = normalize_ascii(text)
    text = text.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")

    result = []
    for raw_line in text.split("\n"):
        raw_line = raw_line.strip()

        if not raw_line:
            result.append("")
            continue

        words = raw_line.split(" ")
        current = ""

        for word in words:
            if not word:
                continue

            if len(current) + len(word) + (1 if current else 0) <= width:
                current = word if not current else current + " " + word
            else:
                if current:
                    result.append(current)
                current = word

        if current:
            result.append(current)

    return result


def print_poem_to_dp628(poem, style="", whisper="", meta=None):
    try:
        body = ""

        if isinstance(poem, dict):
            # Print English only for stable thermal output.
            body = poem.get("bodyEn", "") or ""
            if not body:
                body = poem.get("body", "") or ""
        else:
            body = str(poem)

        if not body:
            body = "A small feeling moves.\nThis moment remains."

        dp628_init_page()

        dp628_center()
        dp628_line("QUALIA")
        dp628_line("POETIC TRACE")
        dp628_line("----------------")

        dp628_left()
        for line in wrap_english(body, width=30):
            dp628_line(line)

        dp628_center()
        dp628_line("----------------")
        dp628_line("A whispered trace")
        dp628_line("left in this place")

        if meta:
            dp628_line(meta.get("timeTag", ""))
            dp628_line(meta.get("environment", ""))

        dp628_feed(5)

        print("DP-628 poem print done.")

    except Exception as e:
        print("DP-628 poem print failed:", e)
# ==========================================================



def c(r, g, b):
    return image.Color.from_rgb(r, g, b)


BLACK = c(0, 0, 0)
WHITE = c(255, 255, 255)
DARK_GRAY = c(80, 80, 80)
RED = c(200, 40, 40)


def load_font_if_possible():
    try:
        image.load_font(
            "sourcehansans",
            "/maixapp/share/font/SourceHanSansCN-Regular.otf",
            size=24
        )
        image.set_default_font("sourcehansans")
        print("Chinese font loaded.")
    except Exception as e:
        print("Font load skipped:", e)


def make_canvas(w, h):
    img = image.Image(w, h, image.Format.FMT_RGB888)
    img.draw_rect(0, 0, w, h, WHITE, thickness=-1)
    return img


def wait_click(ts):
    pressed_before = False
    last_x, last_y = 0, 0

    while not app.need_exit():
        x, y, pressed = ts.read()

        if pressed:
            pressed_before = True
            last_x, last_y = x, y
        else:
            if pressed_before:
                return last_x, last_y

        time.sleep_ms(30)

    return None, None


def in_box(x, y, box):
    bx, by, bw, bh = box
    return bx <= x <= bx + bw and by <= y <= by + bh


def draw_button(img, box, text, selected=False, scale=1.0):
    x, y, w, h = box
    bg = BLACK if selected else WHITE
    fg = WHITE if selected else BLACK

    img.draw_rect(x, y, w, h, BLACK, thickness=2)
    img.draw_rect(x + 2, y + 2, w - 4, h - 4, bg, thickness=-1)
    img.draw_string(x + 12, y + 14, text, fg, scale=scale)


def show_status(disp, title, line1="", line2=""):
    w, h = disp.width(), disp.height()
    img = make_canvas(w, h)

    img.draw_string(28, 70, title, BLACK, scale=1.0)
    if line1:
        img.draw_string(28, 120, line1, DARK_GRAY, scale=0.8)
    if line2:
        img.draw_string(28, 158, line2, DARK_GRAY, scale=0.8)

    disp.show(img)


def select_poet(disp, ts):
    w, h = disp.width(), disp.height()

    while not app.need_exit():
        img = make_canvas(w, h)
        img.draw_string(22, 18, "QUALIA / SELECT POETIC LENS", BLACK, scale=1.0)

        boxes = []
        top = 70
        btn_h = 52
        gap = 12

        for i, poet in enumerate(POETS):
            box = (30, top + i * (btn_h + gap), w - 60, btn_h)
            boxes.append(box)
            draw_button(img, box, poet, selected=False, scale=1.0)

        img.draw_string(30, h - 36, "Tap a poet to continue", DARK_GRAY, scale=0.8)
        disp.show(img)

        x, y = wait_click(ts)
        if x is None:
            return POETS[-1]

        for i, box in enumerate(boxes):
            if in_box(x, y, box):
                return POETS[i]


def select_duration(disp, ts):
    w, h = disp.width(), disp.height()
    duration = 10

    minus_box = (50, h // 2 - 35, 90, 70)
    plus_box = (w - 140, h // 2 - 35, 90, 70)
    start_box = (70, h - 90, w - 140, 58)

    while not app.need_exit():
        img = make_canvas(w, h)

        img.draw_string(24, 24, "QUALIA / WHISPER CAPTURE", BLACK, scale=1.0)
        img.draw_string(24, 68, "Stable full-recording mode.", DARK_GRAY, scale=0.8)

        draw_button(img, minus_box, "-", selected=False, scale=2.0)
        draw_button(img, plus_box, "+", selected=False, scale=2.0)

        img.draw_string(w // 2 - 35, h // 2 - 36, str(duration), BLACK, scale=3.0)
        img.draw_string(w // 2 - 44, h // 2 + 36, "seconds", DARK_GRAY, scale=0.8)

        draw_button(img, start_box, "START RECORDING", selected=True, scale=1.0)
        disp.show(img)

        x, y = wait_click(ts)

        if in_box(x, y, minus_box):
            duration = max(3, duration - 1)
        elif in_box(x, y, plus_box):
            duration = min(20, duration + 1)
        elif in_box(x, y, start_box):
            return duration


def get_current_hour_safe():
    try:
        now = time.localtime()
        hour_attr = getattr(now, "hour", None)

        if hour_attr is not None:
            if callable(hour_attr):
                return int(hour_attr())
            return int(hour_attr)

    except Exception as e:
        print("Time read failed:", e)

    return 12


def generate_dynamic_metadata():
    hour = get_current_hour_safe()

    if 5 <= hour < 11:
        env = "Crisp morning light"
        time_tag = "Morning"
    elif 11 <= hour < 16:
        env = "Bright midday dynamics"
        time_tag = "Midday"
    elif 16 <= hour < 20:
        env = "Warm golden-hour atmosphere"
        time_tag = "Sunset"
    else:
        env = "Still night atmosphere"
        time_tag = "Night"

    return {
        "timeTag": time_tag,
        "environment": env,
        "location": LOCATION_TEXT
    }


def create_audio_recorder_blocking(path):
    try:
        r = audio.Recorder(
            path,
            sample_rate=16000,
            format=audio.Format.FMT_S16_LE,
            channel=1
        )
        print("Recorder created: 16kHz mono wav, BLOCKING.")
        return r
    except Exception as e:
        print("Recorder detailed init failed, fallback:", e)

    r = audio.Recorder(path)
    print("Recorder created: default wav, BLOCKING.")
    return r


def record_whisper_blocking(disp, duration):
    try:
        if os.path.exists(AUDIO_PATH):
            os.remove(AUDIO_PATH)
    except Exception:
        pass

    w, h = disp.width(), disp.height()

    img = make_canvas(w, h)
    img.draw_string(28, 60, "WHISPER NOW", BLACK, scale=1.2)
    img.draw_string(28, 120, "Recording your full voice.", DARK_GRAY, scale=0.8)
    img.draw_string(28, 160, "Please speak clearly near MaixCAM.", DARK_GRAY, scale=0.8)
    img.draw_string(28, 220, "Duration: " + str(duration) + " seconds", BLACK, scale=0.9)
    img.draw_circle(w - 70, 82, 10, RED, thickness=-1)
    disp.show(img)

    time.sleep_ms(500)

    recorder = create_audio_recorder_blocking(AUDIO_PATH)

    try:
        recorder.volume(100)
    except Exception as e:
        print("Set volume warning:", e)

    print("Blocking audio recording started:", AUDIO_PATH)
    print("Target duration:", duration, "seconds")

    try:
        print("Audio sample rate:", recorder.sample_rate())
        print("Audio channel:", recorder.channel())
    except Exception as e:
        print("Cannot read recorder info:", e)

    try:
        recorder.record(duration * 1000)
    except Exception as e:
        print("Blocking record error:", e)

    try:
        recorder.finish()
    except Exception as e:
        print("Recorder finish warning:", e)

    try:
        del recorder
    except Exception:
        pass

    print("Blocking audio recording finished.")

    try:
        file_size = os.path.getsize(AUDIO_PATH)
        print("Saved audio file size:", file_size)

        expected_min = int(duration * 16000 * 2 * 0.75)
        print("Expected minimum useful size:", expected_min)

        if file_size < expected_min:
            print("WARNING: audio file is still too small. Recording may be incomplete.")
    except Exception as e:
        print("Cannot read audio file size:", e)

    return AUDIO_PATH


def mosaic_blur(img, level):
    level = max(1, min(level, 14))

    small_w = max(24, int(CAM_W / level))
    small_h = max(18, int(CAM_H / level))

    small = img.resize(small_w, small_h)
    blurred = small.resize(CAM_W, CAM_H)
    return blurred


def capture_blurred_image_after_audio(cam, disp):
    start = time.ticks_ms()
    duration = 2500
    last_blurred = None

    while not app.need_exit():
        elapsed = time.ticks_ms() - start
        raw = cam.read()

        progress = min(1.0, elapsed / duration)
        blur_level = int(1 + progress * 13)

        shown = mosaic_blur(raw, blur_level)
        last_blurred = shown

        shown.draw_rect(0, 0, CAM_W, 72, BLACK, thickness=-1)
        shown.draw_string(18, 12, "DECODING QUALIA", WHITE, scale=1.0)
        shown.draw_string(18, 42, "Capturing blurred visual trace", WHITE, scale=0.65)

        disp.show(shown)

        if elapsed >= duration:
            break

        time.sleep_ms(30)

    return last_blurred


def file_to_base64_data_url(path, mime_type):
    with open(path, "rb") as f:
        data = f.read()

    b64 = base64.b64encode(data).decode("utf-8")
    return "data:" + mime_type + ";base64," + b64


def image_to_data_url(img):
    jpeg = img.to_format(image.Format.FMT_JPEG)
    jpeg_bytes = jpeg.to_bytes()
    b64 = base64.b64encode(jpeg_bytes).decode("utf-8")
    return "data:image/jpeg;base64," + b64


def extract_asr_text_from_response(data):
    try:
        content = data["choices"][0]["message"]["content"]

        if isinstance(content, str):
            return content.strip()

        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    if "text" in item:
                        parts.append(str(item["text"]))
                    elif item.get("type") == "text" and "text" in item:
                        parts.append(str(item["text"]))
            return "".join(parts).strip()

    except Exception as e:
        print("ASR parse warning:", e)

    return ""


def call_qwen_asr(audio_path):
    print("Encoding whisper audio...")
    audio_data_url = file_to_base64_data_url(audio_path, "audio/wav")

    payload = {
        "model": ASR_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_audio",
                        "input_audio": {
                            "data": audio_data_url
                        }
                    }
                ]
            }
        ],
        "stream": False,
        # Do not force a single language.
        # Leaving language unset lets Qwen-ASR handle Chinese, English,
        # and mixed Chinese-English speech more robustly.
        "asr_options": {
            "enable_itn": False
        }
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + QWEN_API_KEY
    }

    print("Sending whisper audio to Qwen ASR...")
    response = requests.post(
        QWEN_CHAT_URL,
        headers=headers,
        data=json.dumps(payload).encode("utf-8"),
        timeout=120
    )

    print("ASR HTTP status:", response.status_code)
    print("ASR response:")
    print(response.text)

    if response.status_code != 200:
        raise Exception("ASR API returned non-200 status")

    data = json.loads(response.text)
    whisper_text = extract_asr_text_from_response(data)

    if not whisper_text:
        whisper_text = "我没有听清这段耳语，但此刻仍被记录下来。"

    return whisper_text


def show_whisper_result(disp, whisper):
    w, h = disp.width(), disp.height()
    img = make_canvas(w, h)

    img.draw_string(24, 40, "WHISPER TRANSCRIBED", BLACK, scale=1.0)
    img.draw_rect(22, 82, w - 44, 2, BLACK, thickness=-1)

    img.draw_string(24, 110, "Recognized voice:", DARK_GRAY, scale=0.75)

    display_text = whisper
    if len(display_text) > 75:
        display_text = display_text[:75] + "..."

    img.draw_string(24, 150, display_text, BLACK, scale=0.75)
    img.draw_string(24, h - 70, "Generating poem with this whisper...", DARK_GRAY, scale=0.7)

    disp.show(img)


def build_poem_prompt(style, whisper, meta):
    if style == "Li Bai":
        return f"""
You are Li Bai (李白), the legendary Chinese poet.

Write a classical Chinese poem about the qualia of this exact captured moment.

MULTIMODAL INPUTS:
1. Visual input: the attached image, including light, colors, shapes, blur, objects, and atmosphere.
2. Whisper input transcribed from the user's real voice: "{whisper}"
3. Context metadata:
   - Location: {meta["location"]}
   - Time tag: {meta["timeTag"]}
   - Environment: {meta["environment"]}

RULES:
1. Create a beautiful 4-character Chinese title.
2. bodyCn MUST be exactly 4 lines.
3. Each Chinese line should feel like classical Chinese poetry.
4. bodyEn MUST be a poetic English translation of the 4 Chinese lines.
5. The real whisper must be the emotional core.
6. The visual image must shape concrete imagery.
7. Return ONLY valid JSON. No markdown. No explanation.

JSON format:
{{"title":"中文标题","bodyCn":"第一句<br>第二句<br>第三句<br>第四句","bodyEn":"line 1<br>line 2<br>line 3<br>line 4"}}
"""
    else:
        return f"""
You are a master poet embodying the literary style of {style}.

Write a profound modern poem about the qualia, the subjective feeling, of this exact captured moment.

MULTIMODAL INPUTS:
1. Visual input: the attached image, including light, colors, shapes, blur, objects, and atmosphere.
2. Whisper input transcribed from the user's real voice: "{whisper}"
3. Context metadata:
   - Location: {meta["location"]}
   - Time tag: {meta["timeTag"]}
   - Environment: {meta["environment"]}

RULES:
1. The real spoken whisper must be the emotional core of the poem.
2. The visual image must shape the concrete imagery.
3. The poem must be exactly 6 to 8 lines.
4. Avoid generic words such as "echoes", "shadows", "silence", and "whispers" in the title.
5. Create a specific original title.
6. bodyCn must be a poetic Chinese translation.
7. Return ONLY valid JSON. No markdown. No explanation.

JSON format:
{{"title":"SPECIFIC ORIGINAL TITLE","bodyEn":"Line one<br>Line two<br>Line three<br>Line four<br>Line five<br>Line six","bodyCn":"中文第一行<br>中文第二行<br>中文第三行<br>中文第四行<br>中文第五行<br>中文第六行"}}
"""


def extract_model_text_content(content):
    # Qwen/OpenAI-compatible responses may return either a plain string
    # or a list of content blocks. This makes parsing more tolerant.
    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                if "text" in item:
                    parts.append(str(item["text"]))
                elif item.get("type") == "text" and "text" in item:
                    parts.append(str(item["text"]))
            else:
                parts.append(str(item))
        return "".join(parts).strip()

    return str(content).strip()


def extract_json(text):
    text = extract_model_text_content(text)
    text = text.replace("```json", "").replace("```", "").strip()

    # First try direct parsing.
    try:
        return json.loads(text)
    except Exception:
        pass

    # Then try the broadest JSON object span.
    start = text.find("{")
    end = text.rfind("}")

    if start < 0 or end < 0 or end <= start:
        raise ValueError("No JSON object found in model response: " + text[:160])

    candidate = text[start:end + 1]
    return json.loads(candidate)


def call_qwen_vl(image_data_url, style, whisper, meta):
    payload = {
        "model": VISION_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": build_poem_prompt(style, whisper, meta)
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": image_data_url
                        }
                    }
                ]
            }
        ]
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + QWEN_API_KEY
    }

    print("Sending image + whisper + metadata to Qwen-VL...")
    response = requests.post(
        QWEN_CHAT_URL,
        headers=headers,
        data=json.dumps(payload).encode("utf-8"),
        timeout=120
    )

    print("VL HTTP status:", response.status_code)
    print("VL response:")
    print(response.text)

    if response.status_code != 200:
        raise Exception("Qwen-VL API returned non-200 status")

    data = json.loads(response.text)
    content = data["choices"][0]["message"]["content"]
    text_response = extract_model_text_content(content)

    print("VL parsed content:")
    print(text_response)

    poem = extract_json(text_response)

    # Defensive normalization: guarantee the keys used by screen and printer.
    if "title" not in poem:
        poem["title"] = "QUALIA TRACE"
    if "bodyEn" not in poem:
        poem["bodyEn"] = poem.get("body", "") or "This moment remains."
    if "bodyCn" not in poem:
        poem["bodyCn"] = "此刻被留住"

    return poem


def show_result(disp, poem, style, whisper, meta):
    w, h = disp.width(), disp.height()
    img = make_canvas(w, h)

    title = poem.get("title", "QUALIA")
    body = poem.get("bodyCn", "") if style == "Li Bai" else poem.get("bodyEn", "")
    body = body.replace("<br>", "\n")

    img.draw_string(20, 18, "QUALIA / POEM GENERATED", BLACK, scale=0.9)
    img.draw_rect(18, 55, w - 36, 2, BLACK, thickness=-1)

    img.draw_string(22, 75, title, BLACK, scale=1.2)
    img.draw_string(22, 125, body, BLACK, scale=0.76)

    img.draw_rect(18, h - 112, w - 36, 2, BLACK, thickness=-1)
    img.draw_string(22, h - 98, "Lens: " + style, DARK_GRAY, scale=0.65)

    whisper_line = whisper
    if len(whisper_line) > 52:
        whisper_line = whisper_line[:52] + "..."

    img.draw_string(22, h - 72, "Whisper: " + whisper_line, DARK_GRAY, scale=0.55)
    img.draw_string(22, h - 46, meta["timeTag"] + " / " + meta["environment"], DARK_GRAY, scale=0.55)
    img.draw_string(22, h - 22, "Tap screen to restart", DARK_GRAY, scale=0.55)

    disp.show(img)


def print_poem_to_terminal(poem, style, whisper, meta):
    print("")
    print("========== QUALIA REAL MULTIMODAL CHAIN ==========")
    print("Poetic Lens:", style)
    print("Real Whisper:", whisper)
    print("Time:", meta["timeTag"])
    print("Environment:", meta["environment"])
    print("Location:", meta["location"])
    print("")
    print("Title:", poem.get("title", ""))
    print("")

    if style == "Li Bai":
        print(poem.get("bodyCn", "").replace("<br>", "\n"))
        print("")
        print("---------- English ----------")
        print(poem.get("bodyEn", "").replace("<br>", "\n"))
    else:
        print(poem.get("bodyEn", "").replace("<br>", "\n"))
        print("")
        print("---------- Chinese ----------")
        print(poem.get("bodyCn", "").replace("<br>", "\n"))

    print("==================================================")


def fallback_poem_from_whisper(style, whisper, meta):
    # If the poem-generation API fails, keep the real recognized whisper
    # in the printed result instead of falling back to a completely generic poem.
    safe = str(whisper).strip()
    if not safe or "没有听清" in safe:
        safe = "A small feeling was left here."

    title = "Voice Trace"

    body_en = (
        "I said: " + safe + "<br>"
        "The device kept the sentence<br>"
        "before it became a poem<br>"
        "as a small thermal trace"
    )

    body_cn = (
        "此处留下了一段声音<br>"
        "它还没有完全成为诗<br>"
        "但已经进入这片空间<br>"
        "成为一张小小的热敏痕迹"
    )

    # For Li Bai screen display, keep a four-line Chinese body.
    if style == "Li Bai":
        title = "声痕"

    return {
        "title": title,
        "bodyEn": body_en,
        "bodyCn": body_cn
    }


def main():
    load_font_if_possible()

    disp = display.Display()
    ts = touchscreen.TouchScreen()
    cam = camera.Camera(CAM_W, CAM_H)

    print("QUALIA STABLE REAL MULTIMODAL CHAIN started.")

    while not app.need_exit():
        style = select_poet(disp, ts)
        duration = select_duration(disp, ts)
        meta = generate_dynamic_metadata()

        print("Selected poet:", style)
        print("Selected duration:", duration)

        audio_path = record_whisper_blocking(disp, duration)

        show_status(
            disp,
            "CAPTURING VISUAL TRACE...",
            "Now decoding the scene.",
            "Please wait."
        )

        captured_img = capture_blurred_image_after_audio(cam, disp)

        show_status(
            disp,
            "TRANSCRIBING WHISPER...",
            "Sending full recorded voice to ASR.",
            "Please wait."
        )

        try:
            whisper = call_qwen_asr(audio_path)
        except Exception as e:
            print("ASR error:")
            print(e)
            whisper = "我没有听清这段耳语，但此刻仍被记录下来。"

        print("Transcribed whisper:", whisper)

        show_whisper_result(disp, whisper)
        time.sleep_ms(1800)

        show_status(
            disp,
            "GENERATING POEM...",
            "Vision + real whisper + metadata",
            "Please wait."
        )

        image_data_url = image_to_data_url(captured_img)

        try:
            poem = call_qwen_vl(image_data_url, style, whisper, meta)
        except Exception as e:
            print("Poem generation error:")
            print(e)
            poem = fallback_poem_from_whisper(style, whisper, meta)

        print_poem_to_terminal(poem, style, whisper, meta)

        show_status(
            disp,
            "PRINTING THERMAL TRACE...",
            "Sending poem to DP-628.",
            "Please wait."
        )

        print_poem_to_dp628(poem, style, whisper, meta)

        show_result(disp, poem, style, whisper, meta)

        wait_click(ts)


main()
