# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import messagebox, scrolledtext, filedialog, simpledialog, ttk, font as tkfont
import os, sys, subprocess, shutil, random, configparser, ctypes, csv, io, traceback
import re, threading, urllib.request, hashlib, time, tempfile, base64

VERSION = "1.0"

# ===== 崩溃日志：-w 打包后没有控制台，出错必须落盘，不然就是"窗口一闪就没了" =====
LOG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "67toolbox")
LOG_PATH = os.path.join(LOG_DIR, "_error.log")


def log_crash(where, exc_type, exc, tb):
    try:
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("=== %s  %s ===\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), where))
            f.write("".join(traceback.format_exception(exc_type, exc, tb)))
            f.write("\n")
    except Exception:
        pass

# ===== 单实例锁：只允许开一个 67工具箱 =====
_MUTEX_HANDLE = None


def _focus_existing_window():
    """把已经在跑的那个窗口叫到最前面；找不到就返回 False"""
    try:
        u32 = ctypes.windll.user32
        hwnd = u32.FindWindowW(None, "67工具箱 v" + VERSION)
        if hwnd:
            u32.ShowWindow(hwnd, 9)          # SW_RESTORE：最小化也能还原
            u32.SetForegroundWindow(hwnd)
            return True
    except Exception:
        pass
    return False


def single_instance():
    """第一次启动返回 True；已经有实例在跑返回 False"""
    global _MUTEX_HANDLE
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        _MUTEX_HANDLE = k32.CreateMutexW(None, False, "67Toolbox_SingleInstance")
        if ctypes.get_last_error() == 183:   # ERROR_ALREADY_EXISTS
            return False
    except Exception:
        pass                                  # 拿不到锁不算错，照常启动
    return True




# 按真实像素绘制：否则系统缩放 125% 时窗口会被系统拉伸，内容只显示一半
try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False


# 启动即强制提权：源码运行自己拉一次；打包后由 exe 清单提权，绝不再二次启动
_IS_FROZEN = getattr(sys, "frozen", False)


def _tip(title, text, flags=0x30):
    """Tk 还没起来时用的原生提示框，保证不静默退出"""
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, flags)
    except Exception:
        pass


if not is_admin() and not os.environ.get("67_NO_ELEV"):
    if _IS_FROZEN:
        # 清单要求管理员却还走到这里，说明权限被拿掉了，得说清楚
        _tip("需要管理员权限",
             "67工具箱要以管理员身份运行，清理内存、结束进程这些功能才用得了。\n\n"
             "请右键这个程序，选“以管理员身份运行”。")
        sys.exit()
    if _focus_existing_window():
        sys.exit()
    params = subprocess.list2cmdline(sys.argv[1:]) if len(sys.argv) > 1 else ""
    cwd = os.getcwd()
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, cwd, 1)
    sys.exit()

def net_exe():
    """net.exe 绝对路径：防止精简版系统把 System32 从 PATH 删掉"""
    return os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'net.exe')

def sys_exe(name):
    """System32 下的绝对路径，避免精简版系统把 System32 从 PATH 里删掉"""
    root = os.environ.get('SystemRoot', r'C:\Windows')
    return os.path.join(root, 'System32', name)


def call(exe, args, timeout=8):
    """带超时的静默执行；超时或出错返回 None，主线程绝不死等"""
    try:
        return subprocess.run([exe] + list(args), timeout=timeout,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None
    except Exception:
        return None


def run_in_thread(parent, work, on_done=None, interval=250):
    """耗时操作丢到后台线程，主线程轮询，界面不冻结；父窗关了也安静退出"""
    box = {"done": False, "val": None, "err": None}

    def worker():
        try:
            box["val"] = work()
        except Exception as e:
            box["err"] = e
        finally:
            box["done"] = True

    t = threading.Thread(target=worker)
    t.daemon = True
    t.start()

    def poll():
        try:
            if parent is not None and not parent.winfo_exists():
                return
        except Exception:
            return
        if not box["done"]:
            try:
                parent.after(interval, poll)
            except Exception:
                return
            return
        if on_done is None:
            return
        try:
            on_done(box["val"], box["err"])
        except Exception:
            pass

    try:
        parent.after(interval, poll)
    except Exception:
        pass



if getattr(sys, 'frozen', False):
    BASE_DIR = sys._MEIPASS
    EXE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    EXE_DIR = BASE_DIR


# ===== 数字雨 / 67 模式（同一套引擎，字符集可换）=====
RAIN_MAXTRAIL = 16
# ===== 游戏列表（要加游戏就在这里加一行）=====
# 格式：("Games 下的文件夹名", "启动程序", "界面上显示的名字")
# 例：("pvz", "2.exe", "1. 植物大战僵尸")
GAMES = [
]

# ===== 网址大全（要加网站就在这里加一行）=====
# 格式：("显示名称", "完整网址", "这个站是干什么的")
SITES = [
    ("GitHub", "https://github.com",
     "全球最大的代码托管平台，找开源项目、下工具、看别人写的程序"),
    ("CurseForge", "https://www.curseforge.com",
     "Minecraft 及其它游戏的模组、整合包、插件集散地"),
    ("Modrinth", "https://modrinth.com",
     "Minecraft 模组与整合包下载站，开源、没广告、更新快"),
    ("MC百科", "https://www.mcmod.cn",
     "中文我的世界百科，查模组、物品、合成配方和教程"),
    ("维基百科", "https://zh.wikipedia.org",
     "中文维基百科，查人物、历史、科学等百科词条"),
    ("微软", "https://www.microsoft.com/zh-cn",
     "微软官网，下载系统镜像、Office、运行库"),
    ("MSDN", "https://msdn.itellyou.cn",
     "MSDN 我告诉你，微软原版系统镜像与工具资源库"),
    ("爱发电", "https://afdian.com",
     "创作者赞助平台，给喜欢的作者或项目打赏支持"),
    ("谷歌商店", "https://play.google.com/store",
     "Google Play 官方应用商店，安卓应用与游戏"),
    ("CSDN博客", "https://blog.csdn.net",
     "国内程序员的博客社区，搜报错信息、看技术教程"),
    ("中国红客联盟", "https://www.chinesehongker.com",
     "网络安全技术社区与论坛，看安全资讯和技术贴"),
    ("微信", "https://weixin.qq.com",
     "微信官网，下载电脑版和手机版客户端"),
    ("QQ", "https://im.qq.com",
     "QQ 官网，下载电脑版与手机版客户端"),
    ("钉钉", "https://www.dingtalk.com",
     "钉钉官网，企业办公、在线课堂用的客户端"),
    ("多邻国", "https://www.duolingo.com",
     "多邻国，免费学外语的语言学习网站"),
    ("我的世界", "https://www.minecraft.net/zh-hans",
     "Minecraft 国际版官网，正版购买与新闻"),
    ("我的世界中国版", "https://mc.163.com",
     "网易代理的我的世界国服官网，免费下载客户端"),
]

# 3D 地球：真实帧源 + 清 ANSI 用的正则
EARTH_URL = "https://ascii.live/earth"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
CONFIG = {}


def effect_matrix_rain(chars="01", title="数字雨", overlay=""):
    win = tk.Toplevel()
    win.title(title)
    win.configure(bg="#000000")
    SW = win.winfo_screenwidth()
    SH = win.winfo_screenheight()
    WW = min(900, SW - 80)
    WH = min(620, SH - 140)
    win.geometry("%dx%d+%d+%d" % (WW, WH, (SW - WW) // 2, (SH - WH) // 2))
    # 能拖边、能最大化、能全屏，随便缩放
    win.resizable(True, True)
    win.minsize(360, 240)

    cv = tk.Canvas(win, bg="#000000", highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)
    win.update_idletasks()

    CW, CH = 26, 30
    FONT = ("Consolas", 22, "bold")
    SPEEDS = (0.35, 0.45, 0.55, 0.7, 0.85)
    MIN_TRAIL = 8
    MT = RAIN_MAXTRAIL
    st = {"alive": True, "job": None, "cols": 0, "rows": 0,
          "pool": [], "rain": [], "w": 0, "h": 0}

    def rebuild():
        """按当前画布尺寸重建列：改窗口大小后雨仍然铺满整屏"""
        if not st["alive"]:
            return
        try:
            w = max(1, cv.winfo_width())
            h = max(1, cv.winfo_height())
        except tk.TclError:
            st["alive"] = False
            return
        if w < 60 or h < 60:
            return
        st["w"], st["h"] = w, h
        cols = max(1, w // CW)
        rows = max(2, h // CH)
        st["cols"], st["rows"] = cols, rows
        cv.delete("all")
        st["pool"] = []
        st["rain"] = []
        for c in range(cols):
            items = []
            for _ in range(MT):
                items.append(cv.create_text(c * CW + CW // 2, 0, text="",
                                            fill="#000000", font=FONT, state="hidden"))
            st["pool"].append(items)
            st["rain"].append({
                "y": float(-random.randint(0, rows * 2)),
                "spd": random.choice(SPEEDS),
                "trail": random.randint(MIN_TRAIL, max(MIN_TRAIL, min(MT, rows - 1))),
                "chars": [random.choice(chars) for _ in range(MT)],
            })
        if overlay:
            cv.create_text(w // 2, 40, text=overlay, fill="#00ff66",
                           font=("微软雅黑", 22, "bold"))
        tip = cv.create_text(w - 96, h - 24, text="ESC / 回车 退出",
                             fill="#1f5c1f", font=("微软雅黑", 11))
        win.after(4000, lambda: cv.delete(tip))

    def on_resize(event=None):
        if not st["alive"]:
            return
        if st["job"]:
            try:
                win.after_cancel(st["job"])
            except Exception:
                pass
        try:
            st["job"] = win.after(160, rebuild)
        except tk.TclError:
            st["alive"] = False

    def tick():
        if not st["alive"]:
            return
        try:
            if not win.winfo_exists():
                st["alive"] = False
                return
            cols, rows = st["cols"], st["rows"]
            if cols and rows:
                rain, pool = st["rain"], st["pool"]
                for c in range(cols):
                    col = rain[c]
                    col["y"] += col["spd"]
                    if col["y"] - col["trail"] > rows:
                        col["y"] = float(-random.randint(0, rows))
                        col["spd"] = random.choice(SPEEDS)
                        col["trail"] = random.randint(MIN_TRAIL,
                                                      max(MIN_TRAIL, min(MT, rows - 1)))
                        col["chars"] = [random.choice(chars) for _ in range(MT)]
                    for i in range(MT):
                        if random.random() < 0.04:
                            col["chars"][i] = random.choice(chars)

                    head = int(col["y"])
                    tl = min(col["trail"], MT)
                    items = pool[c]
                    for k in range(MT):
                        it = items[k]
                        if k < tl:
                            r = head - k
                            if 0 <= r < rows:
                                if k == 0:
                                    color = "#e8ffe8"
                                elif k == 1:
                                    color = "#7dff7d"
                                else:
                                    t = 1.0 - float(k) / tl
                                    g = int(255 * (t ** 1.1))
                                    if g < 14:
                                        g = 0
                                    color = "#00%02x00" % g
                                cv.coords(it, c * CW + CW // 2, r * CH + CH // 2)
                                cv.itemconfig(it, text=col["chars"][k], fill=color,
                                              state="normal")
                                continue
                        cv.itemconfig(it, state="hidden")
        except tk.TclError:
            # 窗口被主程序一起关掉时，画布已经没了，安静收工
            st["alive"] = False
            return
        try:
            win.after(70, tick)
        except tk.TclError:
            st["alive"] = False

    def close_rain(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    def on_destroy(event=None):
        try:
            if event is None or event.widget is win:
                st["alive"] = False
        except Exception:
            st["alive"] = False

    win.bind("<Escape>", close_rain)
    win.bind("<Return>", close_rain)
    win.bind("<KP_Enter>", close_rain)
    cv.bind("<Escape>", close_rain)
    cv.bind("<Return>", close_rain)
    cv.bind("<Configure>", on_resize)
    win.bind("<Destroy>", on_destroy)
    win.protocol("WM_DELETE_WINDOW", close_rain)
    win.focus_force()
    rebuild()
    tick()

# ==================== V4.4 新增：全屏特效公共件 ====================
FULLSCREEN_TIP = "按 ESC 或回车 退出"


def _fx_win(title, bg="#000000"):
    """全屏特效窗口：无边框、置顶、铺满整块屏幕。返回 (窗口, 画布, 屏宽, 屏高)"""
    win = tk.Toplevel()
    win.title(title)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg=bg)
    cv = tk.Canvas(win, bg=bg, highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)
    return win, cv, sw, sh


def _fx_tip(cv, w, h, text=FULLSCREEN_TIP, color="#4a4a4a", size=11):
    """底部居中一行退出提示，所有全屏窗口都靠它告诉用户怎么走"""
    cv.create_text(w // 2, h - 28, text=text, fill=color,
                   font=("微软雅黑", size), tags="tip")


def _fx_exit(win, cv, state):
    """ESC / 回车 / 点关闭 三条路都能干净退出，同时把循环标志放倒"""
    def close(event=None):
        state["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    for w in (win, cv):
        w.bind("<Escape>", close)
        w.bind("<Return>", close)
        w.bind("<KP_Enter>", close)
    win.bind("<Destroy>", lambda e: state.update(alive=False))
    win.protocol("WM_DELETE_WINDOW", close)
    try:
        win.focus_force()
    except Exception:
        pass
    return close


def effect_starfield():
    """星空穿越：光点从屏幕中心往外冲，近了被拉成速度线"""
    win, cv, sw, sh = _fx_win("星空穿越　　" + FULLSCREEN_TIP)
    cx, cy = sw / 2.0, sh / 2.0
    base = min(sw, sh) * 0.55
    st = {"alive": True}
    N = 190
    stars = []
    items = []
    for _ in range(N):
        stars.append([random.uniform(-1.0, 1.0),
                      random.uniform(-1.0, 1.0),
                      random.uniform(0.12, 1.0)])
        items.append(cv.create_line(0, 0, 0, 0, fill="#ffffff"))

    _fx_tip(cv, sw, sh)

    def proj(x, y, z):
        s = 0.16 / z
        return cx + x * s * base, cy + y * s * base

    def tick():
        if not st["alive"]:
            return
        try:
            for i in range(N):
                s = stars[i]
                z0 = s[2]
                # 越近跑得越快，这就是"往你脸上撞"的感觉
                s[2] = z0 - (0.010 + 0.028 * (1.0 - z0))
                if s[2] <= 0.10:
                    s[0] = random.uniform(-1.0, 1.0)
                    s[1] = random.uniform(-1.0, 1.0)
                    s[2] = 1.0
                    cv.coords(items[i], 0, 0, 0, 0)
                    continue
                x1, y1 = proj(s[0], s[1], z0)
                x2, y2 = proj(s[0], s[1], s[2])
                cv.coords(items[i], x1, y1, x2, y2)
                near = 1.0 - s[2]
                g = int(120 + 135 * near)
                if g > 255:
                    g = 255
                cv.itemconfig(items[i],
                              fill="#%02x%02x%02x" % (g, g, min(255, g + 18)),
                              width=1 if near < 0.55 else 2)
            win.after(40, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_plasma():
    """等离子云：整屏彩色斑纹缓慢流动，紫红蓝绿互相渗透"""
    import math, colorsys
    win, cv, sw, sh = _fx_win("等离子云　　" + FULLSCREEN_TIP, bg="#08000f")
    cell = max(26, min(sw, sh) // 20)
    cols = sw // cell + 1
    rows = sh // cell + 1
    rects = []
    for r in range(rows):
        for c in range(cols):
            rects.append(cv.create_rectangle(c * cell, r * cell,
                                             c * cell + cell, r * cell + cell,
                                             outline="", fill="#000000"))
    # 256 色表：每帧只查表，不再逐个算 HSV，老机器才跑得动
    # 色相只走青-蓝-紫-粉这一段，暗部压到接近黑，出来才是云雾不是热成像
    pal = []
    for i in range(256):
        v = i / 255.0
        rr, gg, bb = colorsys.hsv_to_rgb(0.52 + 0.42 * v, 0.74, 0.22 + 0.78 * (v ** 1.2))
        pal.append("#%02x%02x%02x" % (int(rr * 255), int(gg * 255), int(bb * 255)))

    st = {"alive": True, "t": 0.0}
    _fx_tip(cv, sw, sh, color="#6b5b7a")

    def tick():
        if not st["alive"]:
            return
        try:
            t = st["t"]
            st["t"] = t + 0.085
            k = 0
            for r in range(rows):
                yy = r * 0.26
                for c in range(cols):
                    xx = c * 0.26
                    v = (math.sin(xx + t)
                         + math.sin(yy * 1.13 + t * 1.17)
                         + math.sin((xx + yy) * 0.55 + t * 0.79)
                         + math.sin(math.sqrt(xx * xx + yy * yy) * 0.9 - t * 1.23))
                    idx = int((v / 4.0 + 0.5) * 255.0) & 255
                    cv.itemconfig(rects[k], fill=pal[idx])
                    k += 1
            win.after(115, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_kaleidoscope():
    """万花筒：随手画一笔，同时在 24 个方向上镜像复制，越积越满"""
    import math, colorsys
    win, cv, sw, sh = _fx_win("万花筒　　" + FULLSCREEN_TIP, bg="#050505")
    cx, cy = sw / 2.0, sh / 2.0
    R = min(sw, sh) * 0.46
    st = {"alive": True, "hue": random.random(), "groups": []}
    SEG = 12
    TAU = 2.0 * math.pi

    _fx_tip(cv, sw, sh)

    def tick():
        if not st["alive"]:
            return
        try:
            st["hue"] = (st["hue"] + 0.026) % 1.0
            rr, gg, bb = colorsys.hsv_to_rgb(st["hue"], 0.72, 1.0)
            col = "#%02x%02x%02x" % (int(rr * 255), int(gg * 255), int(bb * 255))

            # 随手一笔：极坐标里随机起点 + 随机方向的一段
            r1 = random.uniform(0.10, 1.0) * R
            a1 = random.uniform(0.0, TAU)
            ln = random.uniform(0.05, 0.34) * R
            ang = random.uniform(0.0, TAU)
            x1 = math.cos(a1) * r1
            y1 = math.sin(a1) * r1
            x2 = x1 + math.cos(ang) * ln
            y2 = y1 + math.sin(ang) * ln

            g = []
            for k in range(SEG):
                th = k * TAU / SEG
                ca, sa = math.cos(th), math.sin(th)
                for mirror in (1, -1):
                    px, py = x1 * mirror, y1
                    qx, qy = x2 * mirror, y2
                    X1 = cx + px * ca - py * sa
                    Y1 = cy + px * sa + py * ca
                    X2 = cx + qx * ca - qy * sa
                    Y2 = cy + qx * sa + qy * ca
                    g.append(cv.create_line(X1, Y1, X2, Y2, fill=col, width=2))
            st["groups"].append(g)
            # 满了就把最老的一批擦掉，画面一直保持密度不糊成一团
            if len(st["groups"]) > 24:
                for it in st["groups"].pop(0):
                    cv.delete(it)
            win.after(85, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_cube():
    """旋转立方体：线框在转，八个顶点标 A 到 H"""
    import math
    win, cv, sw, sh = _fx_win("旋转立方体　　" + FULLSCREEN_TIP)
    cx, cy = sw / 2.0, sh / 2.0
    S = min(sw, sh) * 0.26
    V = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    E = [(0, 1), (1, 2), (2, 3), (3, 0),
         (4, 5), (5, 6), (6, 7), (7, 4),
         (0, 4), (1, 5), (2, 6), (3, 7)]
    LET = "ABCDEFGH"

    cv.create_text(cx, cy - S * 1.75, text="线框立方体", fill="#2f5c3f",
                   font=("微软雅黑", 13))
    lines = [cv.create_line(0, 0, 0, 0, fill="#00c853", width=2) for _ in E]
    dots = [cv.create_oval(0, 0, 0, 0, outline="", fill="#ffffff") for _ in V]
    labs = [cv.create_text(0, 0, text=LET[i], fill="#69f0ae",
                           font=("Consolas", 13, "bold")) for i in range(8)]

    _fx_tip(cv, sw, sh)

    st = {"alive": True, "a": 0.0, "b": 0.0}

    def tick():
        if not st["alive"]:
            return
        try:
            st["a"] += 0.021
            st["b"] += 0.013
            ca, sa = math.cos(st["a"]), math.sin(st["a"])
            cb, sb = math.cos(st["b"]), math.sin(st["b"])
            P = []
            for (x, y, z) in V:
                x1 = x * cb + z * sb
                z1 = -x * sb + z * cb
                y2 = y * ca - z1 * sa
                z2 = y * sa + z1 * ca
                d = 3.4
                k = d / (d - z2)
                P.append((cx + x1 * S * k, cy + y2 * S * k, z2))
            for i, (p, q) in enumerate(E):
                x1, y1, z1 = P[p]
                x2, y2, z2 = P[q]
                cv.coords(lines[i], x1, y1, x2, y2)
                # 靠前的棱亮一点，立体感就出来了
                g = int(120 + 110 * ((z1 + z2) / 2.0 + 1.0) / 2.0)
                cv.itemconfig(lines[i], fill="#%02x%02x%02x" % (0, min(255, g), int(g * 0.55)))
            for i, (x, y, z) in enumerate(P):
                cv.coords(dots[i], x - 3, y - 3, x + 3, y + 3)
                cv.coords(labs[i], x + 13, y - 13)
            win.after(40, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_particle_text(text="这不是蓝屏"):
    """文字粒子：一句话先炸成几百个点乱飞，再自己聚回原来的字"""
    win, cv, sw, sh = _fx_win("文字粒子　　" + FULLSCREEN_TIP)
    scale = max(4, min(sw, sh) // 150)
    H = 16 * scale
    cells = []
    for ch in text:
        cells.append(_char_rows(ch, scale))
    gap = scale * 6
    total = sum(w for w, _ in cells) + gap * max(0, len(cells) - 1)
    x0 = max(8, (sw - total) // 2)
    y0 = max(8, (sh - H) // 2)

    # 把字模里点亮的像素全部取出来，当作粒子的落点
    pts = []
    px0 = x0
    for (w, rows) in cells:
        for ry, bits in enumerate(rows):
            if not bits:
                continue
            for rx in range(w):
                if bits & (1 << (w - 1 - rx)):
                    pts.append((px0 + rx, y0 + ry))
        px0 += w + gap
    if len(pts) > 400:
        stepf = len(pts) / 400.0
        pts = [pts[int(i * stepf)] for i in range(400)]
    if not pts:
        pts = [(sw // 2, sh // 2)]

    P = []
    for (tx, ty) in pts:
        P.append([random.uniform(0.0, float(sw)), random.uniform(0.0, float(sh)),
                  random.uniform(-3.2, 3.2), random.uniform(-3.2, 3.2),
                  float(tx), float(ty)])
    ovals = [cv.create_oval(0, 0, 0, 0, outline="", fill="#00e676") for _ in P]
    lab = cv.create_text(sw // 2, 46, text="", fill="#1f5c3f", font=("微软雅黑", 13))

    _fx_tip(cv, sw, sh)

    st = {"alive": True, "f": 0}
    FS, GS, HD = 42, 48, 46      # 乱飞 / 聚合 / 停留 各多少帧

    def scatter():
        for p in P:
            p[2] = random.uniform(-3.2, 3.2)
            p[3] = random.uniform(-3.2, 3.2)

    def tick():
        if not st["alive"]:
            return
        try:
            st["f"] += 1
            f = st["f"]
            if f < FS:
                mode = "free"
            elif f < FS + GS:
                mode = "gather"
            elif f < FS + GS + HD:
                mode = "hold"
            else:
                st["f"] = 0
                scatter()
                mode = "free"

            if mode == "free":
                for i in range(len(P)):
                    p = P[i]
                    p[0] += p[2]
                    p[1] += p[3]
                    if p[0] < 0.0:
                        p[0] = 0.0
                        p[2] = -p[2]
                    elif p[0] > sw:
                        p[0] = float(sw)
                        p[2] = -p[2]
                    if p[1] < 0.0:
                        p[1] = 0.0
                        p[3] = -p[3]
                    elif p[1] > sh:
                        p[1] = float(sh)
                        p[3] = -p[3]
                    cv.coords(ovals[i], p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2)
                cv.itemconfig(lab, text="")
            elif mode == "gather":
                for i in range(len(P)):
                    p = P[i]
                    p[0] += (p[4] - p[0]) * 0.14
                    p[1] += (p[5] - p[1]) * 0.14
                    cv.coords(ovals[i], p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2)
            else:
                cv.itemconfig(lab, text="全部归位")

            win.after(45, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_tunnel():
    """时间隧道：一圈圈方框从中心往外冲，越冲越快"""
    win, cv, sw, sh = _fx_win("时间隧道　　" + FULLSCREEN_TIP)
    cx, cy = sw / 2.0, sh / 2.0
    S = min(sw, sh) * 0.16
    N = 34
    SPAN = 0.085
    zs = []
    rects = []
    for i in range(N):
        zs.append(0.10 + i * SPAN)
        rects.append(cv.create_rectangle(0, 0, 0, 0, outline="#0a2438", width=2))

    _fx_tip(cv, sw, sh)

    st = {"alive": True}

    def tick():
        if not st["alive"]:
            return
        try:
            for i in range(N):
                zs[i] -= 0.052
                if zs[i] < 0.10:
                    zs[i] += N * SPAN
                z = zs[i]
                hw = S / z
                hh = hw * 0.62
                cv.coords(rects[i], cx - hw, cy - hh, cx + hw, cy + hh)
                # 远端偏暗，近端发白发蓝，深度感就靠这个
                g = min(255, int(30 + 225 * (1.0 - (z - 0.10) / (N * SPAN))))
                cv.itemconfig(rects[i],
                              outline="#%02x%02x%02x" % (int(g * 0.45), int(g * 0.8), g),
                              width=1 if z > 1.6 else (2 if z > 0.6 else 3))
            win.after(40, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_static_snow():
    """静电雪花：老电视没信号的满屏噪点，外加一条横向滚动的亮带"""
    win, cv, sw, sh = _fx_win("静电雪花　　" + FULLSCREEN_TIP)
    cell = max(14, sw // 46)
    cols = max(20, sw // cell)
    rows = max(12, sh // cell)
    total = cols * rows
    rects = []
    for r in range(rows):
        for c in range(cols):
            rects.append(cv.create_rectangle(c * cell, r * cell,
                                             c * cell + cell, r * cell + cell,
                                             outline="", fill="#000000"))
    band = cv.create_rectangle(0, 0, sw, cell + 6, outline="", fill="#3a3a3a")
    _fx_tip(cv, sw, sh, color="#7a7a7a")
    cv.tag_raise(band)
    cv.tag_raise("tip")

    st = {"alive": True, "by": -40.0}

    def tick():
        if not st["alive"]:
            return
        try:
            # 每帧只刷三分之一格子：全刷在老机器上会拖成幻灯片
            for _ in range(total // 3):
                k = random.randrange(total)
                if random.random() < 0.11:
                    g = random.randint(150, 255)
                else:
                    g = random.randint(0, 64)
                cv.itemconfig(rects[k], fill="#%02x%02x%02x" % (g, g, g))
            st["by"] += 11.0
            if st["by"] > sh:
                st["by"] = -40.0
            cv.coords(band, 0, st["by"], sw, st["by"] + cell + 6)
            win.after(55, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_life():
    """生命游戏：黑白格子自己长出会动、会死的图案"""
    win, cv, sw, sh = _fx_win("生命游戏　　" + FULLSCREEN_TIP)
    cols = max(24, min(44, sw // 44))
    cell = sw // cols
    rows = max(12, sh // cell)
    rects = []
    for r in range(rows):
        for c in range(cols):
            rects.append(cv.create_rectangle(c * cell, r * cell,
                                             c * cell + cell - 1, r * cell + cell - 1,
                                             outline="", fill="#000000"))
    cur = bytearray(cols * rows)
    for i in range(cols * rows):
        if random.random() < 0.22:
            cur[i] = 1
            cv.itemconfig(rects[i], fill="#00e676")
    lab = cv.create_text(sw // 2, 40, text="", fill="#1f5c3f", font=("微软雅黑", 13))
    _fx_tip(cv, sw, sh)

    st = {"alive": True, "gen": 0}

    def step():
        nxt = bytearray(cols * rows)
        for r in range(rows):
            r0 = (r - 1) % rows
            r1 = (r + 1) % rows
            base = r * cols
            b0 = r0 * cols
            b1 = r1 * cols
            for c in range(cols):
                c0 = (c - 1) % cols
                c1 = (c + 1) % cols
                n = (cur[b0 + c0] + cur[b0 + c] + cur[b0 + c1]
                     + cur[base + c0] + cur[base + c1]
                     + cur[b1 + c0] + cur[b1 + c] + cur[b1 + c1])
                alive = cur[base + c]
                if n == 3 or (alive and n == 2):
                    nxt[base + c] = 1
        return nxt

    def tick():
        if not st["alive"]:
            return
        try:
            nxt = step()
            for i in range(cols * rows):
                if nxt[i] != cur[i]:
                    cv.itemconfig(rects[i],
                                  fill="#00e676" if nxt[i] else "#000000")
            cur[:] = nxt
            st["gen"] += 1
            cv.itemconfig(lab, text="第 %d 代" % st["gen"])
            win.after(130, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def effect_3d_earth():
    win = tk.Toplevel()
    win.title("3D 字符地球　　ESC / 回车 退出")
    win.configure(bg="#000000")
    cv = tk.Canvas(win, bg="#000000", highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)

    SW = win.winfo_screenwidth()
    SH = win.winfo_screenheight()
    WW = min(900, SW - 60)
    WH = min(660, SH - 110)
    win.geometry("%dx%d+%d+%d" % (WW, WH,
                                  max(0, (SW - WW) // 2), max(0, (SH - WH) // 2)))
    win.resizable(True, True)
    win.minsize(360, 260)

    items = []
    for r in range(40):
        items.append(cv.create_text(9, 9, text="", anchor="nw", fill="#d8d8d8"))

    state = {"alive": True, "frame": None, "err": None, "got": False,
             "laid": False, "job": None, "sig": None, "seq": 0, "drawn": -1}

    def reader():
        try:
            req = urllib.request.Request(EARTH_URL, headers={"User-Agent": "Mozilla/5.0"})
            resp = urllib.request.urlopen(req, timeout=10)
            buf = ""
            while state["alive"]:
                chunk = resp.read(2048)
                if not chunk:
                    break
                buf += chunk.decode("utf-8", "ignore")
                if "\x1b[2J" in buf:
                    parts = buf.split("\x1b[2J")
                    buf = parts[-1]
                    for part in parts[:-1]:
                        txt = ANSI_RE.sub("", part).strip("\n")
                        if txt.strip():
                            state["frame"] = txt
                            state["got"] = True
                            state["seq"] += 1
            if not state["got"]:
                state["err"] = "服务器没有返回画面"
        except Exception as e:
            state["err"] = str(e)

    def shape_of(lines):
        """把帧形状量化，避免每帧微小差异都触发重排"""
        if not lines:
            return (0, 0)
        return (len(lines), max(len(l.rstrip()) for l in lines) // 4)

    def layout(lines):
        """按当前窗口大小挑字号：窗口越大字越大，放大后整帧依然看得全"""
        if not lines or state["frame"] is None:
            return
        try:
            avail_w = max(200, cv.winfo_width() - 24)
            avail_h = max(160, cv.winfo_height() - 24)
        except tk.TclError:
            state["alive"] = False
            return
        chosen = None
        for sz in range(40, 5, -1):
            f = tkfont.Font(family="Consolas", size=sz)
            w = max(f.measure(l.rstrip()) for l in lines)
            lh = max(10, f.metrics("linespace"))
            need_w = w + 8
            need_h = len(lines) * lh + 8
            chosen = (sz, f, lh, need_w, need_h)
            if need_w <= avail_w and need_h <= avail_h:
                break
        sz, f, lh, need_w, need_h = chosen
        x0 = max(6, (avail_w - need_w) // 2 + 12)
        y0 = max(6, (avail_h - need_h) // 2 + 12)
        for r in range(len(items)):
            cv.itemconfig(items[r], font=f)
            cv.coords(items[r], x0, y0 + r * lh)
        state["laid"] = True
        state["sig"] = shape_of(lines)

    def on_resize(event=None):
        if not state["alive"] or not state["frame"]:
            return
        if state["job"]:
            try:
                win.after_cancel(state["job"])
            except Exception:
                pass
        try:
            state["job"] = win.after(160, lambda: layout(state["frame"].split("\n")))
        except tk.TclError:
            state["alive"] = False

    def tick():
        if not state["alive"]:
            return
        try:
            if not win.winfo_exists():
                state["alive"] = False
                return
            if state["frame"]:
                lines = state["frame"].split("\n")
                while lines and not lines[-1].strip():
                    lines.pop()
                # 帧的尺寸变了（比如刚接到真正的第一帧）就重算一次字号
                if not state["laid"] or shape_of(lines) != state["sig"]:
                    layout(lines)
                if state["drawn"] != state["seq"]:
                    for r in range(len(items)):
                        cv.itemconfig(items[r], text=lines[r] if r < len(lines) else "",
                                      fill="#d8d8d8")
                    state["drawn"] = state["seq"]
            elif state["err"]:
                cv.coords(items[0], 20, 20)
                cv.coords(items[1], 20, 60)
                cv.itemconfig(items[0], text="连接失败：" + state["err"][:70], fill="#ff8888")
                cv.itemconfig(items[1], text="需要能访问 ascii.live 的网络", fill="#888888")
            else:
                cv.coords(items[0], 20, 20)
                cv.itemconfig(items[0], text="正在连接 ascii.live ...", fill="#888888")
        except tk.TclError:
            state["alive"] = False
            return
        try:
            win.after(90, tick)
        except tk.TclError:
            state["alive"] = False

    def close_earth(event=None):
        state["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    def on_destroy(event=None):
        try:
            if event is None or event.widget is win:
                state["alive"] = False
        except Exception:
            state["alive"] = False

    win.bind("<Escape>", close_earth)
    win.bind("<Return>", close_earth)
    win.bind("<KP_Enter>", close_earth)
    cv.bind("<Escape>", close_earth)
    cv.bind("<Return>", close_earth)
    cv.bind("<Configure>", on_resize)
    win.bind("<Destroy>", on_destroy)
    win.protocol("WM_DELETE_WINDOW", close_earth)

    th = threading.Thread(target=reader)
    th.daemon = True
    th.start()
    tick()
    set_status("正在连接 ascii.live，首次画面需要 2-5 秒")
    flash_tip(root_window(), "正在连接 ascii.live ...\n\n需要联网，首次出画面要 2-5 秒。\n"
                             "窗口可以随意放大缩小、双击标题栏最大化；\n"
                             "看完按 ESC 或回车关闭。", 7000)


def effect_disk_scan():
    messagebox.showinfo("提示", "将弹出CMD列出C盘全部文件，文件多会很卡！\n\n"
                                "CMD 窗口本身就是普通窗口，可随意拖大、最大化，"
                                "关掉它或按 Ctrl+C 即停止。")
    try:
        subprocess.Popen([sys_exe("cmd.exe"), "/k",
                          "title Disk Scanner && color 0A && dir C:\\ /s /b"],
                         cwd=os.environ.get("SystemRoot", "C:\\Windows"),
                         creationflags=0x00000010)
    except Exception as e:
        messagebox.showerror("启动失败", "扫盘窗口无法启动：\n%s" % e)


def prank_user_split():
    if not ask_warn("极危警告", "即将新建 3 个本地用户账号！\n请勿在公共电脑使用！\n\n确定继续吗？", key="user"):
        return
    exe = net_exe()
    if not os.path.exists(exe):
        messagebox.showerror("失败", "找不到系统组件 net.exe：\n%s\n\n你的系统可能被精简过。" % exe)
        return
    parent = root_window()

    def work():
        success = 0
        failed = []
        for i in range(1, 4):
            uname = "分裂用户%d" % i
            chk = call(exe, ["user", uname], timeout=8)
            if chk is None:
                failed.append("%s：查询超时（8 秒无响应）" % uname)
                continue
            if chk.returncode == 0:
                failed.append("%s：已存在，已跳过" % uname)
                continue
            ret = call(exe, ["user", uname, "123456", "/add"], timeout=12)
            if ret is None:
                failed.append("%s：创建超时（12 秒无响应）" % uname)
            elif ret.returncode == 0:
                success += 1
            else:
                failed.append("%s：创建失败（返回码 %s）" % (uname, ret.returncode))
        return success, failed

    def done(res, err):
        if err:
            messagebox.showerror("失败", "创建用户时出错：\n%s" % err)
            return
        success, failed = res
        tip = "成功创建 %d 个用户。" % success
        if failed:
            tip += "\n\n未成功：\n" + "\n".join(failed)
        set_status("用户分裂完成：成功 %d 个" % success)
        if success:
            messagebox.showinfo("完成", tip)
        else:
            messagebox.showwarning("完成", tip)

    set_status("正在创建分裂用户，界面不会卡住…")
    run_in_thread(parent, work, done)



# ==================== V4.4 新增：整蛊（全部走长警告，不进静音名单） ====================
def prank_guard(name, lines):
    """整蛊前的长警告。这里故意不给「下次不再显示」：
    每次点都得从头看完，静音名单里也永远不会有这些条目。"""
    body = "\n".join(lines)
    return messagebox.askokcancel(
        "先读完这段话：" + name,
        body,
        icon="warning",
        default="cancel",
        parent=root_window())


def prank_win_update():
    """假的 Windows 更新：百分比卡在 35 来回晃，永远装不完"""
    if not prank_guard("假的 Windows 更新", [
        "接下来屏幕上会出现一个「正在配置 Windows 更新」的全屏界面。",
        "",
        "它是假的：系统不会安装任何更新，不会修改任何文件，",
        "也不会重启你的电脑。屏幕上那个百分比会一直卡在 35% 附近，",
        "这是故意做的，不是你的电脑坏了。",
        "",
        "全屏窗口会盖住底下所有程序，请先把正在写的东西保存好。",
        "想退出：按 ESC 或回车，随时都能走。",
    ]):
        return
    win, cv, sw, sh = _fx_win("正在配置 Windows 更新", bg="#0b3d91")
    cv.create_text(56, 64, text="正在配置 Windows 更新", anchor="nw",
                   fill="#ffffff", font=("微软雅黑", 26, "bold"))
    cv.create_text(58, 108, text="第 3 阶段，共 3 阶段：正在安装更新", anchor="nw",
                   fill="#cfe0ff", font=("微软雅黑", 14))

    cy = sh // 2
    arc = cv.create_arc(sw // 2 - 34, cy - 96, sw // 2 + 34, cy - 28,
                        start=0, extent=110, style="arc",
                        outline="#ffffff", width=5)
    pct = cv.create_text(sw // 2, cy + 18, text="0%", fill="#ffffff",
                         font=("微软雅黑", 46, "bold"))
    sub = cv.create_text(sw // 2, cy + 66, text="安装更新 1，共 24",
                         fill="#cfe0ff", font=("微软雅黑", 13))
    cv.create_text(sw // 2, sh - 92, text="请不要关闭计算机。", fill="#ffffff",
                   font=("微软雅黑", 15))
    _fx_tip(cv, sw, sh, color="#7f9fd6", text="这是模拟界面 · 按 ESC 或回车 退出")

    st = {"alive": True, "p": 0.0, "ang": 0.0, "f": 0}

    def tick():
        if not st["alive"]:
            return
        try:
            st["f"] += 1
            st["ang"] = (st["ang"] - 14) % 360
            cv.itemconfig(arc, start=st["ang"])
            if st["p"] < 35.0:
                st["p"] = min(35.0, st["p"] + random.uniform(0.3, 1.1))
            else:
                # 卡住以后就在 34 到 36 之间荡，永远不给 100
                st["p"] += random.uniform(-0.6, 0.6)
                if st["p"] > 36.0:
                    st["p"] = 36.0
                elif st["p"] < 34.0:
                    st["p"] = 34.0
                if st["f"] % 60 == 0:
                    st["p"] = 33.0
            cv.itemconfig(pct, text="%d%%" % int(st["p"]))
            done_n = max(1, int(st["p"] / 35.0 * 24))
            if done_n > 24:
                done_n = 24
            cv.itemconfig(sub, text="安装更新 %d，共 24" % done_n)
            win.after(160, tick)
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def prank_chkdsk():
    """假磁盘检查：黑屏扫 C 盘，最后报错并假装 5 秒后重启"""
    if not prank_guard("假的磁盘检查", [
        "接下来是一整个黑屏的 chkdsk 磁盘检查界面，",
        "会一行行往上滚文件记录，最后告诉你「发现错误，5 秒后重启」。",
        "",
        "它完全是假的：不扫描任何磁盘，不修复任何东西，",
        "倒计时结束也不会真的重启，只是把窗口关掉。",
        "",
        "全屏会盖住底下所有程序。按 ESC 或回车随时可退出。",
    ]):
        return
    win = tk.Toplevel()
    win.title("正在检查磁盘")
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")
    txt = tk.Text(win, bg="#000000", fg="#d6d6d6", font=("Consolas", 12),
                  relief="flat", bd=0, insertwidth=0, padx=40, pady=24)
    txt.pack(fill="both", expand=True)
    tip = tk.Label(win, text="这是模拟界面 · 按 ESC 或回车 退出",
                   bg="#000000", fg="#4a4a4a", font=("微软雅黑", 11))
    tip.pack(pady=(0, 18))

    st = {"alive": True, "stop": False}

    def put(s):
        txt.insert("end", s + "\n")
        txt.see("end")

    def phase1(i=0):
        if not st["alive"]:
            return
        if i == 0:
            put("正在检查文件系统...")
            put("")
            put("文件系统的类型是 NTFS。")
            put("卷标是 Windows 7。")
            put("")
            put("阶段 1: 检查基本文件系统结构...")
        if i >= 100:
            win.after(300, phase2)
            return
        put("  已处理 %d 个文件记录。" % (1374521 + i * 2381))
        win.after(70, lambda: phase1(i + 4))

    def phase2():
        if not st["alive"]:
            return
        put("")
        put("阶段 2: 检查文件名链接...")
        for k in range(6):
            put("  已处理 %d 个索引项。" % (84312 + k * 9127))
            win.update_idletasks()
            time.sleep(0.05)
        put("")
        put("阶段 3: 检查安全描述符...")
        put("  已处理 12847 个文件。")
        put("")
        put("阶段 4: 在 12847 个文件中查找损坏的文件名...")
        win.after(200, phase3)

    def phase3():
        if not st["alive"]:
            return
        for k in range(8):
            put("  已完成 %d%%" % (k * 12 + 4))
            win.update_idletasks()
            time.sleep(0.06)
        put("")
        put("阶段 5: 正在查找坏扇区...")
        for k in range(5):
            put("  已检查 %d 个扇区。" % (2097152 + k * 524288))
            win.update_idletasks()
            time.sleep(0.05)
        put("")
        win.after(300, result)

    def result():
        if not st["alive"]:
            return
        put("Windows 已检查文件系统，并发现一些问题。")
        put("")
        put("  错误类型：索引项错误（3 个）")
        put("  错误类型：安全描述符不一致（1 个）")
        put("")
        put("正在修复...")
        for k in range(4):
            put("  修复进度 %d%%" % (k * 25 + 25))
            win.update_idletasks()
            time.sleep(0.08)
        put("")
        put("Windows 将在 5 秒后重新启动计算机。")
        put("")
        countdown(5)

    def countdown(n):
        if not st["alive"] or st["stop"]:
            return
        if n <= 0:
            put("（模拟结束：没有重启，什么都没发生）")
            win.after(900, close)
            return
        put("  %d ..." % n)
        win.after(1000, lambda: countdown(n - 1))

    def close(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    for w in (win, txt, tip):
        w.bind("<Escape>", close)
        w.bind("<Return>", close)
        w.bind("<KP_Enter>", close)
    win.protocol("WM_DELETE_WINDOW", close)
    try:
        win.focus_force()
    except Exception:
        pass
    win.after(200, phase1)


def prank_antivirus():
    """假杀毒：全屏深度查杀，滚一堆路径，最后报「发现 312 个威胁」"""
    if not prank_guard("假的杀毒扫描", [
        "接下来是一个全屏的「深度查杀」界面，会飞快地滚文件路径，",
        "进度条走满以后用红字告诉你「发现 312 个威胁」。",
        "",
        "这些都是编出来的：程序不会读取你硬盘上的文件，",
        "不会隔离、不会删除任何东西，那个 312 是写死的数字。",
        "",
        "全屏会盖住底下所有程序。按 ESC 或回车随时可退出。",
    ]):
        return
    win = tk.Toplevel()
    win.title("深度查杀")
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#0d1117")

    cv = tk.Canvas(win, height=210, bg="#0d1117", highlightthickness=0, bd=0)
    cv.pack(fill="x")
    cv.create_text(56, 46, text="深度查杀", anchor="nw", fill="#e6edf3",
                   font=("微软雅黑", 24, "bold"))
    cv.create_text(56, 88, text="正在扫描内存、启动项与系统盘", anchor="nw",
                   fill="#7d8590", font=("微软雅黑", 12))
    bw = sw - 112
    cv.create_rectangle(56, 126, 56 + bw, 142, outline="", fill="#21262d")
    bar = cv.create_rectangle(56, 126, 56, 142, outline="", fill="#2f81f7")
    files = cv.create_text(56, 162, text="已扫描 0 个文件", anchor="nw",
                           fill="#7d8590", font=("微软雅黑", 11))
    threat = cv.create_text(sw - 56, 162, text="发现威胁 0", anchor="ne",
                            fill="#7d8590", font=("微软雅黑", 11))

    scan = tk.Text(win, bg="#0d1117", fg="#58a6ff", font=("Consolas", 11),
                   relief="flat", bd=0, insertwidth=0, padx=56, pady=4)
    scan.pack(fill="both", expand=True)
    done = tk.Label(win, text="", bg="#0d1117", fg="#ff4444",
                    font=("微软雅黑", 20, "bold"))
    done.pack(pady=(6, 2))
    tip = tk.Label(win, text="这是模拟界面 · 按 ESC 或回车 退出",
                   bg="#0d1117", fg="#4a4a4a", font=("微软雅黑", 11))
    tip.pack(pady=(0, 16))

    dirs = ["System32\\drivers\\", "System32\\config\\", "Program Files\\Common Files\\",
            "Users\\Public\\AppData\\Local\\Temp\\", "Windows\\Prefetch\\",
            "ProgramData\\Microsoft\\Windows\\", "System32\\catroot\\"]
    names = ["ndis.sys", "tcpip.sys", "kernel32.dll", "shell32.dll", "wininet.dll",
             "setup.exe", "update.dat", "cache.db", "index.tmp", "plugin.dll",
             "runtime.bin", "profile.cfg"]
    st = {"alive": True, "p": 0.0, "cnt": 0}

    def tick():
        if not st["alive"]:
            return
        try:
            st["p"] = min(1.0, st["p"] + random.uniform(0.006, 0.02))
            for _ in range(3):
                ext = random.choice(["C", "D"])
                line = "%s:\\Windows\\%s%s" % (
                    ext, random.choice(dirs), random.choice(names))
                scan.insert("end", line + "\n")
                st["cnt"] += random.randint(7, 41)
            scan.see("end")
            # Text 无限长会吃内存，留最后 400 行就够看
            if int(scan.index("end-1c").split(".")[0]) > 400:
                scan.delete("1.0", "120.0")
            cv.coords(bar, 56, 126, 56 + bw * st["p"], 142)
            cv.itemconfig(files, text="已扫描 %s 个文件" % format(st["cnt"], ","))
            if st["p"] >= 1.0:
                finish()
                return
            win.after(110, tick)
        except tk.TclError:
            st["alive"] = False

    def finish():
        if not st["alive"]:
            return
        try:
            scan.delete("1.0", "end")
            cv.itemconfig(threat, text="发现威胁 312", fill="#ff4444")
            cv.itemconfig(bar, fill="#f85149")
            done.config(text="扫描完成：发现 312 个威胁，已自动隔离（模拟）")
            for line in ["威胁：Trojan.Win32.Fake.gen    位置：C:\\Windows\\System32\\cache.db",
                         "威胁：Backdoor.Agent.Fake        位置：C:\\Users\\Public\\AppData\\Local\\Temp\\plugin.dll",
                         "威胁：Worm.AutoRun.Fake          位置：D:\\setup.exe"]:
                scan.insert("end", line + "\n")
        except tk.TclError:
            st["alive"] = False

    def close(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    for w in (win, cv, scan, done, tip):
        w.bind("<Escape>", close)
        w.bind("<Return>", close)
        w.bind("<KP_Enter>", close)
    win.protocol("WM_DELETE_WINDOW", close)
    try:
        win.focus_force()
    except Exception:
        pass
    tick()


def prank_lock_screen():
    """假锁屏：整屏说电脑被锁了，要输密码，密码还是作者名"""
    if not prank_guard("假的锁屏", [
        "接下来整块屏幕会变成「此计算机已被锁定」，要你输密码才能进去。",
        "",
        "它只是个盖在最上面的窗口：没有真的锁住系统，没有改任何设置，",
        "按 ESC 就能直接退出来，不需要密码。",
        "",
        "想假装被锁住的话，密码是作者名（三个字母加一个数字）。",
        "输错只会让窗口抖一下，不会有别的后果。",
    ]):
        return
    win, cv, sw, sh = _fx_win("此计算机已被锁定", bg="#121417")
    cx = sw // 2

    # 一把锁：锁梁用弧，锁身用圆角矩形（画个方的就行）
    cv.create_arc(cx - 30, 168, cx + 30, 236, start=0, extent=180,
                  style="arc", outline="#8b949e", width=7)
    cv.create_rectangle(cx - 44, 216, cx + 44, 282, outline="", fill="#8b949e")
    cv.create_oval(cx - 7, 240, cx + 7, 254, outline="", fill="#121417")
    cv.create_rectangle(cx - 3, 250, cx + 3, 264, outline="", fill="#121417")

    cv.create_text(cx, 330, text="此计算机已被锁定", fill="#ffffff",
                   font=("微软雅黑", 32, "bold"))
    cv.create_text(cx, 378, text="检测到违规操作，此设备已暂停使用，请联系管理员解锁",
                   fill="#8b949e", font=("微软雅黑", 13))
    cv.create_text(cx, sh - 78, text="输入密码后按 回车 解锁 · 按 ESC 退出",
                   fill="#4a4a4a", font=("微软雅黑", 11))

    box = tk.Frame(win, bg="#121417")
    box.place(relx=0.5, rely=0.62, anchor="center")
    ent = tk.Entry(box, font=("Consolas", 18), width=20, justify="center",
                   bg="#0d1117", fg="#ffffff", insertbackground="#ffffff",
                   relief="flat", bd=0, highlightthickness=1,
                   highlightbackground="#30363d", highlightcolor="#2f81f7")
    ent.pack(ipady=8, padx=2)
    hint = tk.Label(box, text="提示：密码是作者名", bg="#121417", fg="#6e7681",
                    font=("微软雅黑", 12))
    hint.pack(pady=(12, 0))

    st = {"alive": True, "shake": 0}

    def finish():
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    def try_unlock(event=None):
        if not st["alive"]:
            return
        if ent.get().strip().lower() == "cgj9":
            hint.config(text="解锁成功", fg="#3fb950")
            ent.config(state="disabled")
            win.after(750, finish)
            return "break"
        ent.delete(0, "end")
        hint.config(text="密码不对。提示：密码是作者名", fg="#f85149")
        shake(0)
        return "break"

    def shake(n):
        # 抖三下：左右各偏 7 像素，抖完回原位
        if not st["alive"]:
            return
        if n >= 6:
            try:
                win.geometry("%dx%d+0+0" % (sw, sh))
            except tk.TclError:
                pass
            return
        off = 7 if n % 2 == 0 else -7
        try:
            win.geometry("%dx%d+%d+0" % (sw, sh, off))
        except tk.TclError:
            return
        win.after(45, lambda: shake(n + 1))

    def on_close(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    ent.bind("<Return>", try_unlock)
    ent.bind("<KP_Enter>", try_unlock)
    for w in (win, cv):
        w.bind("<Escape>", on_close)
    win.bind("<Return>", lambda e: try_unlock())
    win.protocol("WM_DELETE_WINDOW", on_close)
    try:
        win.focus_force()
        ent.focus_force()
    except Exception:
        pass


def prank_screen_crack():
    """屏幕碎裂：先铺一个假桌面，再从中间炸开满屏裂纹"""
    if not prank_guard("屏幕碎裂", [
        "接下来整块屏幕会盖上一个「桌面」，然后从中间炸开裂纹。",
        "",
        "全是你眼前画出来的线：显卡、屏幕、系统都没有任何问题，",
        "关掉窗口就什么都没了，重启都不用。",
        "",
        "如果这台电脑不是你自己的，建议先别玩这个，容易挨骂。",
        "按 ESC 或回车随时退出。",
    ]):
        return
    import math
    win, cv, sw, sh = _fx_win("屏幕碎裂", bg="#16324f")
    cx, cy = sw / 2.0, sh / 2.0
    maxr = ((sw / 2.0) ** 2 + (sh / 2.0) ** 2) ** 0.5

    # 假桌面：壁纸、图标、任务栏，都是画出来的
    for i, name in enumerate(["我的电脑", "回收站", "学习资料", "67工具箱", "游戏"]):
        x = 40
        y = 40 + i * 96
        cv.create_rectangle(x, y, x + 52, y + 52, outline="", fill="#dfe8f5")
        cv.create_text(x + 26, y + 26, text=name[0], fill="#16324f",
                       font=("微软雅黑", 20, "bold"))
        cv.create_text(x + 26, y + 68, text=name, fill="#e8eef7",
                       font=("微软雅黑", 10))
    cv.create_rectangle(0, sh - 40, sw, sh, outline="", fill="#1f1f1f")
    cv.create_rectangle(6, sh - 35, 96, sh - 5, outline="", fill="#2d6cdf")
    cv.create_text(51, sh - 20, text="开始", fill="#ffffff", font=("微软雅黑", 10))
    cv.create_text(sw - 96, sh - 20, text="14:26", fill="#cfcfcf", font=("微软雅黑", 10))
    _fx_tip(cv, sw, sh, color="#7f9ec4", text="这是模拟界面 · 按 ESC 或回车 退出")

    st = {"alive": True, "i": 0}
    N = 26

    def one_crack(i):
        if not st["alive"]:
            return
        ang = (i * 2.0 * math.pi / N) + random.uniform(-0.12, 0.12)
        x, y = cx, cy
        pts = [x, y]
        for _ in range(random.randint(5, 9)):
            ang += random.uniform(-0.38, 0.38)
            step = random.uniform(0.10, 0.22) * maxr
            x += step * math.cos(ang)
            y += step * math.sin(ang)
            pts.append(x)
            pts.append(y)
            # 半路分叉，碎得更像真的
            if random.random() < 0.22:
                ba = ang + random.uniform(-1.1, 1.1)
                bl = random.uniform(0.05, 0.16) * maxr
                cv.create_line(x, y,
                               x + bl * math.cos(ba),
                               y + bl * math.sin(ba),
                               fill="#e8f1ff", width=1)
        cv.create_line(*pts, fill="#ffffff", width=2, smooth=False)

    def tick():
        if not st["alive"]:
            return
        try:
            if st["i"] < N:
                one_crack(st["i"])
                st["i"] += 1
                win.after(35, tick)
            else:
                # 裂完补几片玻璃渣
                for _ in range(14):
                    px = cx + random.uniform(-0.9, 0.9) * sw * 0.45
                    py = cy + random.uniform(-0.9, 0.9) * sh * 0.45
                    s = random.uniform(14, 46)
                    cv.create_polygon(px, py, px + s, py + s * 0.4,
                                      px + s * 0.3, py + s,
                                      outline="#ffffff", fill="", width=1)
                st["i"] = -1
        except tk.TclError:
            st["alive"] = False

    _fx_exit(win, cv, st)
    tick()


def prank_recycle():
    """假回收站清空：先弹系统原生的确认框，再跑一个小号的「正在删除」进度窗"""
    if not prank_guard("假的回收站清空", [
        "接下来会先弹一个 Windows 自己的确认框，问你要不要永久删除一万多个项目。",
        "点「是」之后会出来一个小窗口，照着系统删文件的样子一行行走。",
        "",
        "一个文件都不会动：它不读回收站、不删任何东西，",
        "滚过去的那些文件名全是随机拼的。",
        "",
        "跑完会说「回收站已清空」，然后自己关掉。",
        "进度窗里按 ESC 或回车随时退出。",
    ]):
        return
    root = root_window()
    kw = {"parent": root} if root is not None else {}
    try:
        go = messagebox.askyesno(
            "删除文件",
            "确实要永久删除这 12847 个项目吗？\n\n"
            "从「回收站」中删除后，这些项目将无法还原。",
            icon="warning", **kw)
    except Exception:
        go = True
    if not go:
        try:
            messagebox.showinfo("回收站", "已取消，回收站里的东西一个都没动。", **kw)
        except Exception:
            pass
        return
    _recycle_progress(root)


def _recycle_progress(root):
    """仿系统「正在删除」小窗：460x176、宋体 9 号、原生进度条"""
    win = tk.Toplevel(root) if root is not None else tk.Toplevel()
    win.title("正在删除")
    win.configure(bg="#f0f0f0")
    win.resizable(False, False)
    try:
        win.attributes("-topmost", True)
    except Exception:
        pass
    ww, hh = 460, 176
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry("%dx%d+%d+%d" % (ww, hh, (sw - ww) // 2, (sh - hh) // 2))

    tk.Label(win, text="正在删除 12847 个项目...", font=("宋体", 9),
             bg="#f0f0f0", fg="#000000").place(x=16, y=12)
    cur = tk.Label(win, text="", font=("宋体", 9), bg="#f0f0f0", fg="#000000",
                   anchor="w", width=48)
    cur.place(x=16, y=34)
    bar = ttk.Progressbar(win, orient="horizontal", mode="determinate",
                          maximum=100, length=428)
    bar.place(x=16, y=62)
    lab = tk.Label(win, text="已删除 0 / 12847 个项目", font=("宋体", 9),
                   bg="#f0f0f0", fg="#000000")
    lab.place(x=16, y=90)

    st = {"alive": True, "p": 0.0}
    docs = ["期末复习提纲.docx", "数学错题本.xlsx", "作文素材.txt", "英语单词表.pdf",
            "物理实验报告.doc", "历史笔记.md", "暑假计划.pptx", "照片_001.jpg"]

    def close(event=None):
        st["alive"] = False
        try:
            win.destroy()
        except Exception:
            pass

    tk.Button(win, text="取消", font=("宋体", 9), width=8,
              command=close).place(x=ww - 90, y=hh - 42)
    tk.Label(win, text="模拟界面 · 按 ESC 或回车 退出", font=("宋体", 8),
             bg="#f0f0f0", fg="#a0a0a0").place(x=16, y=hh - 34)

    def tick():
        if not st["alive"]:
            return
        try:
            st["p"] = min(1.0, st["p"] + random.uniform(0.008, 0.022))
            cur.config(text="C:\\$Recycle.Bin\\S-1-5-21\\" + random.choice(docs))
            bar["value"] = st["p"] * 100.0
            n = int(st["p"] * 12847)
            lab.config(text="已删除 %d / 12847 个项目" % n)
            if st["p"] >= 1.0:
                st["alive"] = False
                win.after(500, finish)
                return
            win.after(80, tick)
        except tk.TclError:
            st["alive"] = False

    def finish():
        try:
            win.destroy()
        except Exception:
            pass
        kw = {"parent": root} if root is not None else {}
        try:
            messagebox.showinfo("回收站", "回收站已清空。", **kw)
        except Exception:
            pass

    for w in (win, bar, cur, lab):
        w.bind("<Escape>", close)
        w.bind("<Return>", close)
        w.bind("<KP_Enter>", close)
    win.protocol("WM_DELETE_WINDOW", close)
    try:
        win.focus_force()
    except Exception:
        pass
    tick()


def prank_lowmem():
    """假内存不足：全用 Windows 自己的 MessageBox，一个一个连弹"""
    if not prank_guard("假的内存不足", [
        "接下来会连着弹出 8 个 Windows 系统自己的「内存不足」对话框。",
        "",
        "框是系统真弹窗（原生 MessageBox），话是编的：",
        "工具箱不申请内存、不改设置、不动任何程序。",
        "",
        "点「确定」会紧接着弹下一个，弹完 8 个就结束。",
        "按 ESC 或回车同样能关掉当前这个。",
    ]):
        return
    root = root_window()
    kw = {"parent": root} if root is not None else {}
    total = 8
    texts = [
        ("内存不足", "无法打开此程序。\n\n内存不足，无法运行此程序，请关闭一些窗口后再试。"),
        ("内存不足", "系统资源不足，无法完成请求的服务。"),
        ("Windows 虚拟内存不足", "你的系统虚拟内存太低。\n\nWindows 正在增加虚拟内存分页文件的大小。"),
        ("内存不足", "执行该操作需要更多内存。\n\n请关闭一些程序，然后重试。"),
    ]
    st = {"i": 0, "go": True}

    def next_one():
        if not st["go"] or st["i"] >= total:
            return
        title, text = texts[st["i"] % len(texts)]
        st["i"] += 1
        try:
            messagebox.showerror(title, text, **kw)
        except Exception:
            st["go"] = False
            return
        if st["go"] and st["i"] < total and root is not None:
            root.after(120, next_one)

    next_one()


def prank_disk_split():
    if not ask_warn("确认", "是否在桌面生成大量虚假磁盘快捷方式？\n（可在【设置】→ 清理虚假磁盘 里一键清理）",
                    key="disk", danger=False, yes="生成"):
        return
    desktop = os.path.join(os.environ.get('USERPROFILE', ''), 'Desktop')
    if not os.path.isdir(desktop):
        messagebox.showerror("失败", "找不到桌面目录：\n%s" % desktop)
        return
    parent = root_window()

    def work():
        target_txt = os.path.join(EXE_DIR, "_67tool_target.txt")
        with open(target_txt, "w", encoding="utf-8") as f:
            f.write("这是一个整蛊用的虚假磁盘。")

        vbs_path = os.path.join(EXE_DIR, "_67tool_c.vbs")
        # VBS 字符串里的双引号要写成两个，否则路径一含引号脚本就废
        tgt = target_txt.replace('"', '""')
        lines = ['Set oWS = WScript.CreateObject("WScript.Shell")']
        for i in range(1, 31):
            lnk = os.path.join(desktop, "本地磁盘 (Z%d).lnk" % i).replace('"', '""')
            lines.append('Set oL = oWS.CreateShortcut("%s")' % lnk)
            lines.append('oL.TargetPath = "%s"' % tgt)
            lines.append("oL.Save")
        script = "\r\n".join(lines) + "\r\n"
        try:
            with open(vbs_path, "w", encoding="gbk") as f:
                f.write(script)
        except UnicodeEncodeError:
            raise RuntimeError("程序所在的文件夹路径里有 VBS 写不进去的字符（生僻字或表情）。\n"
                               "把【67工具箱】整个移到 D:\\67 这种纯英文路径再试。")
        ret = subprocess.run([sys_exe("cscript.exe"), "//nologo", vbs_path],
                             timeout=20, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return ret

    def done(res, err):
        if isinstance(err, PermissionError):
            messagebox.showerror("失败", "写入失败：程序所在文件夹没有写权限。\n"
                                       "请把【67工具箱】整个文件夹移到桌面或 D 盘再试。")
            return
        if err:
            messagebox.showerror("失败", "生成虚假磁盘时出错：\n%s" % err)
            return
        if res.returncode == 0:
            set_status("已生成 30 个虚假磁盘")
            messagebox.showinfo("完成", "成功生成了 30 个虚假磁盘。")
        else:
            detail = (res.stdout or res.stderr or b"").decode("gbk", "replace").strip()
            messagebox.showerror("失败", "生成失败（返回码 %s），可能被安全软件拦截。\n\n%s"
                                 % (res.returncode, detail[:300]))

    set_status("正在生成虚假磁盘，界面不会卡住…")
    run_in_thread(parent, work, done)


def self_restore_users():
    exe = net_exe()
    if not os.path.exists(exe):
        messagebox.showerror("失败", "找不到系统组件 net.exe：\n%s" % exe)
        return
    parent = root_window()

    def work():
        success = 0
        timeout = 0
        for i in range(1, 4):
            ret = call(exe, ["user", "分裂用户%d" % i, "/delete"], timeout=8)
            if ret is None:
                timeout += 1
            elif ret.returncode == 0:
                success += 1
        return success, timeout

    def done(res, err):
        if err:
            messagebox.showerror("失败", "删除用户时出错：\n%s" % err)
            return
        success, timeout = res
        msg = "成功删除了 %d 个分裂用户。" % success if success else \
              "没有找到可删除的分裂用户，可能本来就没创建过。"
        if timeout:
            msg += "\n\n有 %d 个查询超时（系统响应太慢），可稍后再试一次。" % timeout
        set_status("恢复分裂用户：删除 %d 个" % success)
        messagebox.showinfo("恢复", msg)

    set_status("正在删除分裂用户，界面不会卡住…")
    run_in_thread(parent, work, done)


def self_clean_fake_drives():
    try:
        desktop = os.path.join(os.environ['USERPROFILE'], 'Desktop')
        if not os.path.isdir(desktop):
            messagebox.showerror("失败", "找不到桌面目录：\n%s" % desktop)
            return
        count = 0
        for f in os.listdir(desktop):
            if (f.startswith("本地磁盘 (Z") or f.startswith("本地磁盘(Z")) and f.endswith(".lnk"):
                try:
                    os.remove(os.path.join(desktop, f))
                    count += 1
                except Exception:
                    pass
        lost = 0
        for extra in ["_67tool_target.txt", "_67tool_c.vbs"]:
            p = os.path.join(EXE_DIR, extra)
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    lost += 1
        msg = "清理了 %d 个假磁盘及临时文件。" % count
        if lost:
            msg += "\n（有 %d 个临时文件删不掉，可能正在被占用）" % lost
        if count == 0 and lost == 0:
            msg = "桌面上没有找到虚假磁盘，可能已经清理过了。"
        messagebox.showinfo("恢复", msg)
    except Exception as e:
        messagebox.showerror("失败", "清理时出错：\n%s" % e)

def clean_memory():
    if not ask_warn("高危警告", "强行关闭高占用进程！\n未保存的数据会直接丢失！\n\n确定继续吗？", key="mem"):
        return
    self_exe = os.path.basename(sys.executable).lower()

    # ================= 免杀白名单（Win7 专用）=================
    # 【1】Win7 内核与登录会话：杀掉直接蓝屏 / 注销 / 进不去桌面
    core_sys = {"system", "system idle process", "registry", "memory compression",
                "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
                "lsass.exe", "lsm.exe", "svchost.exe", "userinit.exe", "logonui.exe",
                "consent.exe", "dwm.exe", "conhost.exe", "fontdrvhost.exe",
                "wudfhost.exe", "spoolsv.exe", "audiodg.exe", "dllhost.exe",
                "sihost.exe", "rundll32.exe", "msdtc.exe", "wmiprvse.exe",
                "sppsvc.exe", "vssvc.exe", "wlanext.exe"}
    # 【2】Win7 桌面外壳：杀掉任务栏、开始菜单会闪一下重启
    shell_ui = {"explorer.exe", "tabtip.exe", "ctfmon.exe",
                "taskhost.exe", "taskhostw.exe", "taskmgr.exe"}
    # 【3】Win7 索引服务：常驻上百兆，杀了会重建索引、硬盘狂读
    index_svc = {"searchindexer.exe", "searchprotocolhost.exe", "searchfilterhost.exe"}
    # 【4】安装 / 更新 / Defender 本体 / 远程桌面：中途杀掉容易把系统搞坏或断连
    system_misc = {"trustedinstaller.exe", "tiworker.exe", "msiexec.exe",
                   "wuauclt.exe", "msmpeng.exe", "nissrv.exe",
                   "mstsc.exe", "rdpclip.exe", "tscon.exe"}
    # 【5】自身：打包后 main.exe；用源码跑时是 python.exe
    self_chain = {"python.exe", "pythonw.exe", "python3.exe", "python3.8.exe",
                  "py.exe", "pyw.exe", self_exe}
    # 【6】Win10/11 兜底（Win7 上不存在，留着防同学用新系统）
    win10_backup = {"searchhost.exe", "startmenuexperiencehost.exe",
                    "shellexperiencehost.exe", "textinputhost.exe",
                    "runtimebroker.exe", "applicationframehost.exe", "lockapp.exe",
                    "securityhealthservice.exe", "securityhealthsystray.exe",
                    "smartscreen.exe", "usoclient.exe", "musnotification.exe"}

    safe = (core_sys | shell_ui | index_svc | system_misc | self_chain | win10_backup)
    parent = root_window()

    def work():
        killed = 0
        failed = 0
        try:
            out = subprocess.run([sys_exe("tasklist.exe"), "/fo", "csv", "/nh"],
                                 timeout=15, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL).stdout
            text = out.decode("gbk", errors="replace")
        except subprocess.TimeoutExpired:
            raise RuntimeError("读取进程列表超时（15 秒），系统可能已经卡住了")

        for row in csv.reader(io.StringIO(text)):
            if len(row) < 5:
                continue
            name = row[0].lower()
            pid = row[1]
            mem_str = row[4].replace(',', '').replace(' K', '').strip()
            try:
                mem_kb = int(mem_str)
            except ValueError:
                continue
            if name in safe or mem_kb <= 102400:
                continue
            try:
                ret = subprocess.run([sys_exe("taskkill.exe"), "/f", "/pid", pid],
                                     timeout=6, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                if ret.returncode == 0:
                    killed += 1
                else:
                    failed += 1
            except subprocess.TimeoutExpired:
                failed += 1
            except Exception:
                failed += 1
        return (killed, failed)

    def done(res, err):
        if err:
            messagebox.showerror("错误", "内存清理失败：\n%s" % err)
            return
        killed, failed = res
        set_status("内存清理完成：结束 %d 个进程" % killed)
        if killed or failed:
            messagebox.showinfo("完成", "释放了 %d 个进程，%d 个受阻。" % (killed, failed))
        else:
            messagebox.showinfo("完成", "没有找到超过 100MB 的可清理进程，内存本来就挺干净。")

    set_status("正在扫描并清理高占用进程，界面不会卡住…")
    run_in_thread(parent, work, done)


def clean_temp(parent=None):
    if not ask_warn("提示", "清理 Temp 目录和回收站？\n文件多时需要几十秒，期间界面不会卡死。",
                    key="temp", danger=False, yes="清理"):
        return
    if parent is None:
        parent = root_window()

    def work():
        count = 0
        temp = os.environ.get('TEMP')
        if temp and os.path.isdir(temp):
            try:
                entries = os.listdir(temp)
            except Exception:
                entries = []
            for i in entries:
                # 跳过自己：PyInstaller 单文件模式会把自身解压到 %TEMP%\_MEIxxxx
                if i.upper().startswith("_MEI"):
                    continue
                p = os.path.join(temp, i)
                try:
                    if os.path.isdir(p) and not os.path.islink(p):
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        os.remove(p)
                except Exception:
                    pass
                # 真删掉了才计数，被占用的不虚报
                try:
                    if not os.path.exists(p):
                        count += 1
                except Exception:
                    pass
        # 回收站：直接调 shell32，Win7 的 PowerShell 2.0 没有 Clear-RecycleBin 这个命令
        try:
            hr = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)
            rb = "已清空" if hr == 0 else "跳过（返回码 %s）" % hr
        except Exception as e:
            rb = "失败：%s" % e
        return (count, rb)

    def done(res, err):
        if err:
            messagebox.showerror("清理失败", "清理过程出错：\n%s" % err)
            return
        count, rb = res
        set_status("垃圾清理完成：Temp %d 项，回收站 %s" % (count, rb))
        if count == 0:
            messagebox.showinfo("完成", "Temp 目录基本是空的。\n\n回收站：" + rb)
        else:
            messagebox.showinfo("完成", "清理完毕。\n\nTemp 删除项：%d\n回收站：%s" % (count, rb))

    set_status("正在清理 Temp 和回收站，请稍候…")
    run_in_thread(parent, work, done)


def prank_screen_flash(root):
    win = tk.Toplevel(root)
    win.attributes("-fullscreen", True, "-topmost", True)
    win.configure(bg="black")
    win.focus_force()
    state = {"stop": False}

    def stop_flash(_=None):
        if state["stop"]:
            return
        state["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass

    label = tk.Label(win, text="屏幕乱闪中\n按 ESC 或回车退出",
                     font=("微软雅黑", 20, "bold"), bg="black", fg="white")
    label.pack(pady=60)

    def loop():
        if state["stop"]:
            return
        try:
            if not win.winfo_exists():
                return
        except Exception:
            return
        c = random.choice(["#ff0000", "#00ff00", "#0000ff", "#ffffff", "#ffff00"])
        try:
            win.configure(bg=c)
            label.configure(bg=c)
        except Exception:
            return
        win.after(300, loop)

    win.bind("<Escape>", stop_flash)
    win.bind("<Return>", stop_flash)
    win.bind("<KP_Enter>", stop_flash)
    win.bind("<Destroy>", lambda e: state.update(stop=True))
    win.protocol("WM_DELETE_WINDOW", stop_flash)
    set_status("屏幕乱闪进行中 · 按 ESC 或回车退出")
    loop()


STATUS = {"var": None}

# 导航红条：当前页下方的高亮指示
NAV_BAR = "#e53935"
NAV_BAR_H = 4


def root_window():
    try:
        return tk._default_root
    except Exception:
        return None


def set_status(text):
    """更新主窗口底部状态栏"""
    v = STATUS.get("var")
    if v is not None:
        try:
            v.set(text)
        except Exception:
            pass


def flash_tip(parent, text, ms=6000):
    """右下角浮出提示，几秒后自动消失，不打断操作"""
    try:
        win = tk.Toplevel(parent)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#111111")
        tk.Label(win, text=text, font=("微软雅黑", 10), bg="#111111", fg="#00ff88",
                 justify="left", wraplength=430).pack(padx=16, pady=12)
        win.update_idletasks()
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        w = win.winfo_width()
        h = win.winfo_height()
        win.geometry("+%d+%d" % (max(0, sw - w - 30), max(0, sh - h - 70)))
        win.after(ms, win.destroy)
    except Exception:
        pass


# ===== 开发者选项 / 隐藏模式（连点解锁）=====
# 口令只存哈希，源码里看不到明文
HIDDEN_PWD_SHA = "c5f2f671dcf6a61216966f0b0ac3f68501145c66c6302c4f9c137da78dd71cdb"
DEV_CLICKS = 5          # 版本号点好几次解锁开发者选项
AUTHOR_CLICKS = 5       # 作者点好几次弹口令框


def sha256_text(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def pick_source_file():
    """找当前的 .py 源文件：优先 sys.argv[0]，否则取程序目录里最新改过的那个"""
    out = []
    try:
        me = os.path.abspath(sys.argv[0])
        if me.lower().endswith(".py") and os.path.isfile(me):
            out.append(me)
    except Exception:
        pass
    try:
        for n in os.listdir(EXE_DIR):
            if n.lower().endswith(".py"):
                p = os.path.join(EXE_DIR, n)
                if p not in out:
                    out.append(p)
    except Exception:
        pass
    try:
        out.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    except Exception:
        pass
    return out[0] if out else None


def restart_self(root):
    """用新代码重开自己：延迟 3 秒启动，先把当前进程让出来，免得撞上单实例锁"""
    try:
        exe = sys.executable
        args = subprocess.list2cmdline(sys.argv[1:])
        cmd = 'ping -n 3 127.0.0.1 >nul & start "" "%s" %s' % (exe, args)
        subprocess.Popen([sys_exe("cmd.exe"), "/c", cmd],
                         creationflags=0x00000008 | 0x00000200)
    except Exception as e:
        messagebox.showerror("重启失败", "没能启动新进程：\n%s" % e)
        return
    try:
        root.destroy()
    except Exception:
        pass


# ===== 假删除系统：给整蛊流程找素材 =====
def collect_pictures(n=10):
    """从桌面/图片/下载里随机抽图；抽不满就补 None（画空板，节奏照旧）"""
    home = os.path.expanduser("~")
    roots = [os.path.join(home, "Desktop"), os.path.join(home, "OneDrive", "Desktop"),
             os.path.join(home, "Pictures"), os.path.join(home, "OneDrive", "Pictures"),
             os.path.join(home, "Downloads")]
    found = []
    for r in roots:
        if not os.path.isdir(r):
            continue
        for dirpath, dirnames, filenames in os.walk(r):
            try:
                if dirpath[len(r):].count(os.sep) > 2:
                    dirnames[:] = []
                    continue
            except Exception:
                dirnames[:] = []
            for fn in filenames:
                if fn.lower().endswith((".png", ".gif")):
                    found.append(os.path.join(dirpath, fn))
    random.shuffle(found)
    found = found[:n]
    while len(found) < n:
        found.append(None)
    return found


def collect_audio(n=3):
    home = os.path.expanduser("~")
    roots = [os.path.join(home, "Music"), os.path.join(home, "Downloads"),
             os.path.join(home, "Desktop")]
    found = []
    for r in roots:
        if not os.path.isdir(r):
            continue
        for dirpath, dirnames, filenames in os.walk(r):
            try:
                if dirpath[len(r):].count(os.sep) > 2:
                    dirnames[:] = []
                    continue
            except Exception:
                dirnames[:] = []
            for fn in filenames:
                if fn.lower().endswith((".mp3", ".wav")):
                    found.append(os.path.join(dirpath, fn))
    random.shuffle(found)
    return found[:n]


def pop_picture(root, path):
    """在屏幕随机位置弹一张图，5 秒后由调用方关掉"""
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    img = None
    if path:
        try:
            img = tk.PhotoImage(file=path, master=root)
            k = max(1, int(max(img.width() / 520.0, img.height() / 420.0, 1)))
            if k > 1:
                img = img.subsample(k)
        except Exception:
            img = None
    if img is not None:
        lab = tk.Label(win, image=img, bd=0, bg="#000000")
        lab.image = img
        lab.pack()
    else:
        bgc = random.choice(["#1b2430", "#2b1b1b", "#1b2b1b", "#20182b"])
        win.configure(bg=bgc, width=360, height=260)
        tk.Label(win, text="?", font=("微软雅黑", 60, "bold"),
                 bg=bgc, fg="#5a6b7a").place(relx=0.5, rely=0.5, anchor="center")
    win.update_idletasks()
    w = win.winfo_width()
    h = win.winfo_height()
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    x = random.randint(10, max(11, sw - w - 10))
    y = random.randint(10, max(11, sh - h - 60))
    win.geometry("+%d+%d" % (x, y))
    try:
        win.lift()
    except Exception:
        pass
    return win


def play_audio_series(root, paths, done):
    """用 Windows 的 MCI 放 mp3/wav，放完自己 close；没有音频就直接下一步"""
    if not paths:
        root.after(300, done)
        return
    try:
        winmm = ctypes.windll.winmm
    except Exception:
        root.after(300, done)
        return
    st = {"i": 0, "alias": None, "t0": 0.0}

    def close_one():
        if st["alias"]:
            try:
                winmm.mciSendStringW("close %s" % st["alias"], None, 0, None)
            except Exception:
                pass
            st["alias"] = None

    def next_one():
        close_one()
        if st["i"] >= len(paths):
            done()
            return
        p = paths[st["i"]]
        st["i"] += 1
        alias = "f67a%d" % st["i"]
        opened = False
        for cmd in ('open "%s" type mpegvideo alias %s' % (p, alias),
                    'open "%s" alias %s' % (p, alias)):
            try:
                if winmm.mciSendStringW(cmd, None, 0, None) == 0:
                    opened = True
                    break
            except Exception:
                pass
        if not opened:
            root.after(150, next_one)
            return
        try:
            winmm.mciSendStringW("play %s" % alias, None, 0, None)
        except Exception:
            pass
        st["alias"] = alias
        st["t0"] = time.time()

        def poll():
            if st["alias"] != alias:
                return
            buf = ctypes.create_unicode_buffer(32)
            ok = False
            try:
                ok = winmm.mciSendStringW("status %s mode" % alias, buf, 32, None) == 0
            except Exception:
                pass
            mode = buf.value.lower() if ok else ""
            if mode in ("stopped", "") or (time.time() - st["t0"] > 45):
                close_one()
                root.after(250, next_one)
            else:
                root.after(500, poll)

        root.after(500, poll)

    next_one()


BOX_LINES = [
    "别急着删系统，重启一下世界还在",
    "这台电脑陪你写过 67 工具箱",
    "卡了就歇一会儿，不是它的错",
    "键盘你都修好了，还怕它蓝屏吗",
    "删掉的东西不会回来，先备份再说",
    "下周三的信息课，别迟到",
    "内存条累了，它也想下班",
    "你比任何一次蓝屏都更耐摔",
    "把文件放好，把心也放好",
    "跑不动的时候，重启不是结束",
    "我在这儿看着你呢，别乱点",
    "三百六十五天，风扇一天没停过",
    "关机之前，先想想有没有没保存的",
    "愿你的硬盘永远不响",
    "系统可以重装，作业不能重写",
    "数据无价，手要稳",
]


def show_box_wall(root, done):
    """一块块真正的 Windows 窗口（Toplevel）按网格弹出来铺满屏幕；
    最后一个出现后停 5 秒，一起消失。全部自己定位，保证一个都不重叠。"""
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1366, 768

    # 四周各留 6px：不然最后一行贴死屏幕边，DPI 缩放时会被裁掉半条
    aw = sw - 12
    ah = sh - 12
    cols = max(2, int(aw / 250))
    rows = max(2, int(ah / 115))
    n = cols * rows
    lines = []
    while len(lines) < n:
        lines.extend(BOX_LINES)
    lines = lines[:n]
    cw = int(aw / cols)
    chh = int(ah / rows)
    bw = cw - 12
    bh = chh - 12

    wins = []
    st = {"closed": False}

    def close_all():
        if st["closed"]:
            return
        st["closed"] = True
        for w in wins:
            try:
                w.destroy()
            except Exception:
                pass
        del wins[:]
        done()

    def fade_in(w, a=0.25):
        if st["closed"]:
            return
        try:
            if a >= 1.0:
                w.attributes("-alpha", 1.0)
                return
            w.attributes("-alpha", a)
            w.after(28, lambda: fade_in(w, a + 0.25))
        except Exception:
            pass          # 没有合成器就干脆不淡入，直接显示

    def make(idx):
        if st["closed"]:
            return
        if idx >= n:
            root.after(5000, close_all)      # 最后一个出现后停 5 秒
            return
        c = idx % cols
        r = idx // cols
        x = 6 + c * cw
        y = 6 + r * chh
        try:
            w = tk.Toplevel(root)
            w.overrideredirect(True)
            w.geometry("%dx%d+%d+%d" % (bw, bh, x, y))
            w.configure(bg="#9aa4ad")                    # 一圈细边
            try:
                w.attributes("-topmost", True)
                w.attributes("-alpha", 0.25)
            except Exception:
                pass
            box = tk.Frame(w, bg="#ffffff")
            box.pack(fill="both", expand=True, padx=1, pady=1)
            bar = tk.Frame(box, bg="#cfe4f7", height=20)
            bar.pack(fill="x")
            bar.pack_propagate(False)
            tk.Label(bar, text="提 示", font=("微软雅黑", 9, "bold"),
                     bg="#cfe4f7", fg="#123c66", anchor="w",
                     padx=8).pack(fill="both", expand=True)
            tk.Label(box, text=lines[idx], font=("微软雅黑", 10),
                     bg="#ffffff", fg="#111111", justify="center",
                     wraplength=max(120, bw - 26)).pack(
                         fill="both", expand=True, padx=10, pady=(2, 8))
            for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
                w.bind(seq, lambda e: close_all())
            wins.append(w)
            fade_in(w)
        except Exception:
            pass
        root.after(260, lambda: make(idx + 1))

    root.after(300, lambda: make(0))


BSOD_TEXT = """A problem has been detected and Windows has been shut down to prevent damage
to your computer.

CRITICAL_PROCESS_DIED

If this is the first time you've seen this stop error screen,
restart your computer. If this screen appears again, follow
these steps:

Check to make sure any new hardware or software is properly installed.
If this is a new installation, ask your hardware or software manufacturer
for any Windows updates you might need.

If problems continue, disable or remove any newly installed hardware
or software. Disable BIOS memory options such as caching or shadowing.
If you need to use Safe Mode to remove or disable components, restart
your computer, press F8 to select Advanced Startup Options, and then
select Safe Mode.

Technical information:

*** STOP: 0x000000EF (0xFFFFFFFFC0000005, 0xFFFFF80002E8B000,
0x0000000000000000, 0x0000000000000000)

*** ntoskrnl.exe - Address 0xFFFFF80002C9B000 base at 0xFFFFF80002C1A000,
DateStamp 0x4ce78a09

Collecting data for crash dump ...
Initializing disk for crash dump ...
Beginning dump of physical memory."""


# 8x16 点阵字模（ASCII 32-126，每字符 16 字节），横向拉 2 倍后就是老蓝屏那种扁而糙的字
VGA16_B64 = (
    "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"
)


# ================= 复古点阵字：16x16 字模 =================
# 汉字和稀有符号按 16x16 点阵存（框线、块字符是按终端规矩拿尺子画的），
# 显示时横向拉 1.5 倍变成 24x16 —— 又扁又硬，没有一点抗锯齿。
GLYPH16_ORDER_B64 = (
    "wrfigJTigJjigJnigJzigJ3igKbjgIHjgILjgIjjgInjgIrjgIvjgIzjgI3jgI7jgI/jgJDjgJHkuIDkuIrkuIvkuI3kuKrkuK3k"
    "uYjkuZ/kubHkuobku4Dku6Xku7bkv53lgYflhajlhbHlhbPlh7rliIbliLDliLbliqjljYflj5blj6/lkI7lkJHlkK/lkozlm57l"
    "m77lnKjlnLDlpI3lpKflronlrozlr7zlsIblsLHlsY/lt7Lluo/lvIDlvJXlvZXlv4XmiJDmiJbmiYDmiY3miormi5/mjInmlofm"
    "lrDml7bmmK/mnInmnKzmnLrmnZ/mnaXmoLzmo4DmqKHmraPmraXmrrXmsqHmupDmvJTngrnnhLbniYjnjrDnlKjnlLXnlLvnlZnn"
    "moTnm5jnm67noIHnpLrnqIvnrpfns7vnuqbnuqfnu4Tnu4/nu5Pnu5/nu6fnu63nva7og73oh6rok53onILoo4XopoHorqHorr7o"
    "r7fovabova/ov4fov5npgIDpg73ph43pkp/pl63pmLbpmo/pnIDpobvpo47puKPpu5HvvIHvvIjvvInvvIzvvJrvvJvvvJ/vvZ7i"
    "lIDilILilIzilJDilJTilJjilJzilKTilKzilLTilLzilIHilIPilI/ilJPilJfilJvilKPilKvilLPilLvilYvilZDilZHilZTi"
    "lZfilZrilZ3ilaDilaPilabilanilazilpHilpLilpPilojiloTiloDilozilpDilqDilqHilqrilqvilrLilrbilrzil4ril4vi"
    "l4/imabimaPimaDimaXCscOXw7fiiYjiiaDiiaTiiaXiiaHiiJ7iiIXiiIfiiILiiKviiK7iiJHiiI/iiJriiJ3iiKDiiqXiipni"
    "gLvigYLigKDigKHigKLigKXigKbigLDigLLigLPihpDihpHihpLihpPihpTihpXih5Dih5Lih5TCpOKCqcKlwqLCo+KCrMK1wrbC"
    "p8KwwqnCruKEosOkw7bDvMOfw7HDp8Olw6bDuMOww77Fk8O/w4XDhsOYw5DDns6xzrLOs860zrXOts63zrjOu868zr3Ovs+Az4HP"
    "g8+Ez4bPh8+Iz4nOlM6jzqnQltCm0KfQqNCp0KrQq9Cs0K3QrtCv0LbRhtGH0YjRidGK0YvRjNGN0Y7Rj+KFoOKFoeKFouKFo+KF"
    "pOKFpeKFpuKFp+KFqOKFqQ=="
)

GLYPH16_B64 = (
    "AAAAAAAAAAAAAAEAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAEAAQAB"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAGAAYAAgAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQACQAJAAkAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAADYANgASACAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAhCCEIAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAABAADAAMAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAEgACABIAHAAAAAAAAAAAAAAAAAAAAQABAAIABAAIABA"
    "AIAAgABAACAAEAAIAAwABAAAAABAAEAAIAAQAAgABAACAAIABAAIABAAIABgAEAAAAAAAAAAABAAFAAoACgAUAAQAKAAoAAQAFAA"
    "KAAoABQAEAAAAAAQAFAAKAAoABQAEAAKAAoAEAAUACgAKABQABAAAAAAAAA8ACAAIAAgACAAIAAgACAAIAAgAAAAAAAAAAAAAAAA"
    "AAAAAAgACAAIAAgACAAIAAgACAAIAHgAAAAAAAAAAAAAfgBCAFwAQABAAEAAQABAAEAAQABgAAAAAAAAAAAAAAAADAAEAAQABAAE"
    "AAQABAAEAHQAhAD8AAAAAAAAAAB8AHgAcABwAGAAYABgAGAAYABgAGAAcABwAHgAfAAAfAA8ABwAHAAMAAwADAAMAAwADAAMABwA"
    "HAA8AHwAAAAAAAAAAAAAAAAIf/wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQADAAMAAwADAAMYA/gDAAMAAwADAAMAAwB//AAAAAB/"
    "/AMAAwADAAOAA2ADMAMYAwADAAMAAwADAAEAAAAAAH/8AYABAAMAB0ANMBkYIQxBBAEAAQABAAEAAQAAAAMAAwAGgARACTARGCEM"
    "AQABAAEAAQABAAEAAQABAAAAAQABAAEAf/xhDGEIYQhhCH/4YQgBAAEAAQABAAEAAAACAAYABgAMAAiAGIAxgCEAAgAGQAQwCBg/"
    "+DgMAAAAAAAAAYARABEAETgRyB8IGQhRGBEYERARMBAEGAQP/AAAAiAfYGhgCGAJYH9gCGAIYH9gYWBhYGFkYWR/PEAAAAAAAD/4"
    "ABgAIAAAAQABAAEAAQABAAEAAQABAAcAAwAAAAhACEAYQBBAMEA3/HBAUEAQQBBAEEAQQBBAEEAQQAAAAAAwCDAYMhgxGDGYMJAw"
    "EDAwMCAWYDjYYYwCBAgEAAAIQBpAEkASSDf8NEB4QDBEN/wwQDBAMEAwQDBAAEAAABgAG/gSCDIIMggz+HBAMEQ3/DHgMdAyWDRM"
    "OEQgQAAAEAA/vDyMLIwvjGy8bAAv/CwMLCgtOC8QLDgsTCQEAAABAAOABkAEYAgwEBw//AEAAQABEB/wAQABAAEMf/wAAAQgDGAM"
    "YAxof/wMYAxgDGAMbH/8BAAMIBgYMAxABAAACGAEYARABJAf8AEAAQABGB/4A4ACAAJABCAIOAAIAAABAAEIMRgxGDEYMRg/+CEQ"
    "IQwhCCEIIQghCD/4IAgAAAQABEAMIAggEBggDF/0AhACMAYwBDAEIAggEeAgwAAAAAR/pBgkEiQTJH2kACQIJAkkfyQIJAgkDwR4"
    "DEAIAAAABCgkKSR/JEgkf6QIJAgkf6RJJEkkSQRLBEkMCAgAAABABEA8QABEAfx+RBBEEEQ0RCTMRox6jEEIAigAGAAAASAGIDwg"
    "DCAMIAwgDCR//AwgCCAIIAggECAgIAAgAAAAAH+AIgAi/D6MIggiSD5YIlAiMC4wcnBCWAKMAgAAAAAAf/wAEAAQPxAhECEQIRAh"
    "ED8QIRAgEAAQABAAMAAAADAD4DAAMAAwDD/8MAAwADf4JBgkGCQYRBhH+AQAAAABAAMAAgB//GAMYExn7GRMZExkTGfMZExgDGAM"
    "YAgAAAAwH+AQAB/4EAgQCBAIH/gwAD/4KAgoCCgIT/gICAAABgA8AFj8CIwKjH6MGIw8jDqMKIxIjAj8CIwIiAgAAAAAAH/8YAhg"
    "CGfoZEhkSGRIZEhnyGRIYAhgCH/4IAgAAAAAf/xmCGfobEhqiGGIYuhsOGGIYAhjiGBIf/gACAAAAgACAAYIf/wMQAhAGEAwSDP4"
    "EEAQQBBAEEAf/BAAAAAAABBgMkAyQDJMOnx7zDZMMkwySDJIOlhiREMEA/wAAAQADDAP8B/gCCAP4AggD+AKAAfgDEAagAGABvAQ"
    "EAAAAQABAAEAAQABDH/8AwACgAKABkAEQAggGBggHEAEAAABAAEAP/wgDGIIBgB//AQgDGAIQBzAE8AD8A4YMAgAAAEAAQA//CAM"
    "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"
    "eCRD/AAMAAgAGAAAAAA/+DE4NVg1WDEYP/ABGD/4AQB//AAAJJhmTEBEAAAAAAEAAQABAAEAAQABAAEAAQABAAAAAAABAAEAAAAA"
    "AAAEAAgAEAAwACAAIAAgACAAIAAgADAAEAAIAAQAAAAAQAAgABAAGAAIAAgACAAIAAgACAAYABAAIABAAAAAAAAAAAAAAAAAAAAA"
    "AABgADAAIAAgAAAAAAAAAAAAAAAAAAAAAAAAAAAAA4ABAAAAAAAAAAAAAAABAAEAAAAAAAAAAAAAAAAAAQABAAAAAAAAAAAAAQAD"
    "gAGAAQAAAAAAAAAAAAMADMAIYABgAGAAwAGAAwACAAAAAAADAAIAAAAAAAAAAAAAAAAAPgBDhAD4AAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAD/////AAAAAAAAAAAAAAAAAAABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAAAAAAAAAAAAAAA"
    "AAAAAf8B/wGAAYABgAGAAYABgAGAAAAAAAAAAAAAAAAAAAD/gP+AAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAH/Af8AAAAA"
    "AAAAAAAAAAAAAAGAAYABgAGAAYABgAGA/4D/gAAAAAAAAAAAAAAAAAAAAYABgAGAAYABgAGAAYAB/wH/AYABgAGAAYABgAGAAYAB"
    "gAGAAYABgAGAAYABgP+A/4ABgAGAAYABgAGAAYABgAAAAAAAAAAAAAAAAAAA/////wGAAYABgAGAAYABgAGAAYABgAGAAYABgAGA"
    "AYD/////AAAAAAAAAAAAAAAAAAABgAGAAYABgAGAAYABgP////8BgAGAAYABgAGAAYABgAAAAAAAAAAAAAAAAAAA/////wAAAAAA"
    "AAAAAAAAAAAAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYAAAAAAAAAAAAAAAAAAAAH/Af8BgAGAAYABgAGAAYABgAAA"
    "AAAAAAAAAAAAAAAA/4D/gAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYAB/wH/AAAAAAAAAAAAAAAAAAABgAGAAYABgAGAAYAB"
    "gP+A/4AAAAAAAAAAAAAAAAAAAAGAAYABgAGAAYABgAGAAf8B/wGAAYABgAGAAYABgAGAAYABgAGAAYABgAGAAYD/gP+AAYABgAGA"
    "AYABgAGAAYAAAAAAAAAAAAAAAAAAAP////8BgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGA/////wAAAAAAAAAAAAAAAAAAAYAB"
    "gAGAAYABgAGAAYD/////AYABgAGAAYABgAGAAYAAAAAAAAAAAAAAAAAAAP////8AAAAAAAAAAAAAAAAAAAGAAYABgAGAAYABgAGA"
    "AYABgAGAAYABgAGAAYABgAGAAAAAAAAAAAAAAAAAAAAB/wH/AYABgAGAAYABgAGAAYAAAAAAAAAAAAAAAAAAAP+A/4ABgAGAAYAB"
    "gAGAAYABgAGAAYABgAGAAYABgAGAAf8B/wAAAAAAAAAAAAAAAAAAAYABgAGAAYABgAGAAYD/gP+AAAAAAAAAAAAAAAAAAAABgAGA"
    "AYABgAGAAYABgAH/Af8BgAGAAYABgAGAAYABgAGAAYABgAGAAYABgAGA/4D/gAGAAYABgAGAAYABgAGAAAAAAAAAAAAAAAAAAAD/"
    "////AYABgAGAAYABgAGAAYABgAGAAYABgAGAAYABgP////8AAAAAAAAAAAAAAAAAAAGAAYABgAGAAYABgAGA/////wGAAYABgAGA"
    "AYABgAGAqqoAAKqqAACqqgAAqqoAAKqqAACqqgAAqqoAAKqqAACqqlVVqqpVVaqqVVWqqlVVqqpVVaqqVVWqqlVVqqpVVVVV//9V"
    "Vf//VVX//1VV//9VVf//VVX//1VV//9VVf////////////////////////////////////////////8AAAAAAAAAAAAAAAAAAAAA"
    "//////////////////////////////////////////8AAAAAAAAAAAAAAAAAAAAA/wD/AP8A/wD/AP8A/wD/AP8A/wD/AP8A/wD/"
    "AP8A/wAA/wD/AP8A/wD/AP8A/wD/AP8A/wD/AP8A/wD/AP8A/wAAf/5//n/+f/5//n/+f/5//n/+f/5//n/+P/wAAAAAAAA//EAC"
    "QAJAAkACQAJAAkACQAJAAkACQAJAAj/8AAAAAAAAAAAAAAPAA8ADwAPAA8AAAAAAAAAAAAAAAAAAAAAAAAAAAAPAAkACQAJAAkAD"
    "wAAAAAAAAAAAAAAAAAAAAAAAAAAAAYADwAPAB+AH4A/wD/Af+D/8P/x//n/+AAAAACAAOAA+AD8AP8A/8D/8P/4/+D/wP8A/AD4A"
    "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"
    "gAGAAMACQARgBCAceAAAAAA="
)

_REV_BITS = bytes(int("{:08b}".format(i)[::-1], 2) for i in range(256))
_G16_IDX = None
_G16_RAW = None
_G16_CACHE = {}
_VGA_RAW = None


def _g16_init():
    global _G16_IDX, _G16_RAW
    if _G16_IDX is not None:
        return
    order = base64.b64decode(GLYPH16_ORDER_B64).decode("utf-8")
    _G16_RAW = base64.b64decode(GLYPH16_B64)
    _G16_IDX = dict((c, i) for i, c in enumerate(order))


def _vga_raw():
    global _VGA_RAW
    if _VGA_RAW is None:
        _VGA_RAW = base64.b64decode(VGA16_B64)
    return _VGA_RAW


def _char_rows(ch, scale=1):
    """一个字符 → (格宽, 行列表)。行是格宽位的整数，最高位是最左像素。
    汉字/符号是 16 格拉到 24（1.5 倍，扁），ASCII 是 8 格拉到 16（2 倍，方）。
    中英 24:16 的比例就是当年中文 DOS 的双字节排法。"""
    key = (ch, scale)
    got = _G16_CACHE.get(key)
    if got is not None:
        return got
    _g16_init()
    idx = _G16_IDX.get(ch)
    if idx is not None:
        raw = _G16_RAW[idx * 32:(idx + 1) * 32]
        srcw = 16
        src = [(raw[r * 2] << 8) | raw[r * 2 + 1] for r in range(16)]
        w = 24 * scale
    elif 32 <= ord(ch) <= 126:
        vg = _vga_raw()
        base = (ord(ch) - 32) * 16
        srcw = 8
        src = [vg[base + y] for y in range(16)]
        w = 16 * scale
    else:
        srcw = 16
        src = [0] * 16
        w = 24 * scale
    rows = []
    for y in range(16):
        v = src[y]
        bits = 0
        for px in range(w):
            sx = px * srcw // w
            if v & (1 << (srcw - 1 - sx)):
                bits |= 1 << (w - 1 - px)
        for _ in range(scale):
            rows.append(bits)
    _G16_CACHE[key] = (w, rows)
    return (w, rows)


def xbm_text(text, scale=1, name="lin"):
    """把一行文字画成 XBM 位图文本（直接喂 tk.BitmapImage(data=...)），
    不落盘，随便生成多少行都不会堆一堆临时文件。"""
    if not text:
        text = " "
    H = 16 * scale
    bits = [0] * H
    W = 0
    for ch in text:
        cw, g = _char_rows(ch, scale)
        for y in range(H):
            bits[y] = (bits[y] << cw) | g[y]
        W += cw
    nb = (W + 7) // 8
    pad = nb * 8 - W
    head = ["#define %s_width %d" % (name, W),
            "#define %s_height %d" % (name, H),
            "static unsigned char %s_bits[] = {" % name]
    blob = bytearray()
    for y in range(H):
        blob += (bits[y] << pad).to_bytes(nb, "big").translate(_REV_BITS)
    body = []
    for i in range(0, len(blob), 24):
        body.append(",".join("0x%02x" % b for b in blob[i:i + 24]) + ",")
    head.extend(body)
    head.append("};")
    return "\n".join(head) + "\n"


def dot_label(parent, text, fg="#ffffff", bg="#000000", scale=1, master=None):
    """一行文字 → 点阵位图标签。所有复古界面统一走这里，字是硬的、扁的。"""
    bm = tk.BitmapImage(data=xbm_text(text, scale), foreground=fg,
                        background=bg, master=master)
    lab = tk.Label(parent, image=bm, bg=bg, bd=0, highlightthickness=0)
    lab._bm = bm
    return lab


def _bsod_xbm(path, text, cw=16, lh=22, ch=1):
    """把 BSOD 文本用 8x16 点阵字模画成 1-bit 位图（XBM），横向 cw/8 倍拉宽。
    返回 (宽, 高)。位图交给 Tk 上色，不做任何抗锯齿，出来的字就是糙的点阵。"""
    glyphs = base64.b64decode(VGA16_B64)
    lines = text.split("\n")
    maxlen = max(len(l) for l in lines) if lines else 1
    xr = max(1, cw // 8)               # 横向放大倍数
    cw = xr * 8                        # 对齐到 8 像素，XBM 每行才是整字节
    W = maxlen * cw
    H = len(lines) * lh
    rows = []
    for line in lines:
        padded = line.ljust(maxlen)
        for r in range(16):
            payload = bytearray()
            byte, nbits = 0, 0
            for cc in padded:
                o = ord(cc)
                bits = glyphs[(o - 32) * 16 + r] if 32 <= o <= 126 else 0
                for b in range(8):
                    v = 1 if (bits & (0x80 >> b)) else 0
                    for _ in range(xr):
                        byte |= v << nbits
                        nbits += 1
                        if nbits == 8:
                            payload.append(byte)
                            byte, nbits = 0, 0
            if nbits:
                payload.append(byte)
            row = bytes(payload)
            for _ in range(ch):         # 纵向倍数：整行重复，字高了但依旧是硬边
                rows.append(row)
        for _ in range(max(0, lh - 16 * ch)):   # 字下方留的行间距，整行空白
            rows.append(bytes((W + 7) // 8))
    with io.open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("#define bsod_width %d\n" % W)
        f.write("#define bsod_height %d\n" % H)
        f.write("static unsigned char bsod_bits[] = {\n")
        blob = b"".join(rows)
        for i in range(0, len(blob), 24):
            f.write(",".join("0x%02x" % b for b in blob[i:i + 24]) + ",\n")
        f.write("};\n")
    return W, H


def fake_bsod_screen(root):
    """全屏假蓝屏：只放 Win7 那张蓝屏的提示本身，点阵字、扁而糙。
    ESC 或回车随时关闭，不改动任何东西。"""
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1366, 768
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#0000aa")

    lines = BSOD_TEXT.split("\n")
    maxlen = max(len(l) for l in lines)
    cw = 16 if maxlen * 16 <= sw - 24 else 8      # 屏小就不横向放大
    lh = 22                                        # 行距拉开，30 行正好铺到屏幕下部

    img = None
    try:
        xbm = os.path.join(tempfile.gettempdir(), "_67bsod.xbm")
        w, h = _bsod_xbm(xbm, BSOD_TEXT, cw, lh)
        img = tk.BitmapImage(file=xbm, foreground="#ffffff",
                             background="#0000aa", master=root)
        if int(img.width()) < 32 or int(img.height()) < 32:
            img = None
    except Exception:
        img = None

    if img is not None:
        lab = tk.Label(win, image=img, bd=0, bg="#0000aa")
        lab._bm = img          # 位图必须被挂住，否则回收后正文整片空白
        lab.place(x=12, y=10)
    else:
        tk.Label(win, text=BSOD_TEXT, font=(pick_dos_font(), 10), bg="#0000aa",
                 fg="#ffffff", justify="left", anchor="nw").place(x=12, y=10)

    dot_label(win, "模拟 · ESC 或回车退出", "#8a8ae0", "#0000aa",
              master=root).place(relx=1.0, rely=1.0, anchor="se", x=-14, y=-12)

    def close_all(_e=None):
        try:
            win.destroy()
        except Exception:
            pass
        set_status("蓝屏演示结束 · 什么都没发生")

    for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
        win.bind(seq, close_all)
    win.protocol("WM_DELETE_WINDOW", close_all)
    win.focus_force()


def pick_dos_font():
    """挑一个点阵味最重的字体：Windows 上有 Terminal / Fixedsys 就用它们"""
    for fam in ("Terminal", "Fixedsys", "MS Gothic", "Consolas"):
        try:
            f = tkfont.Font(family=fam, size=12)
            real = str(f.actual("family") or "")
            if real and real.strip().lower().split(" ")[0] == fam.strip().lower().split(" ")[0]:
                return fam
        except Exception:
            continue
    return "Consolas"


# 3.1 蓝屏上往下滚的乱码字符：日常根本见不到的框线、块、货币、变音、西里尔
NOISE = ("\u2500\u2502\u250c\u2510\u2514\u2518\u251c\u2524\u252c\u2534\u253c"
         "\u2501\u2503\u250f\u2513\u2517\u251b\u2523\u252b\u2533\u253b\u254b"
         "\u2550\u2551\u2554\u2557\u255a\u255d\u2560\u2563\u2566\u2569\u256c"
         "\u2591\u2592\u2593\u2588\u2584\u2580\u258c\u2590\u25a0\u25a1\u25aa\u25ab"
         "\u25b2\u25b6\u25bc\u25ca\u25cb\u25cf\u2666\u2663\u2660\u2665"
         "\u00b1\u00d7\u00f7\u2248\u2260\u2264\u2265\u2261\u221e\u2205\u2207\u2202"
         "\u222b\u222e\u2211\u220f\u221a\u221d\u2220\u22a5\u2299\u203b\u2042"
         "\u2020\u2021\u2022\u2025\u2026\u2030\u2032\u2033"
         "\u2190\u2191\u2192\u2193\u2194\u2195\u21d0\u21d2\u21d4"
         "\u00a4\u20a9\u00a5\u00a2\u00a3\u20ac\u00b5\u00b6\u00a7\u00b0"
         "\u00a9\u00ae\u2122\u2020\u2021"
         "\u00e4\u00f6\u00fc\u00df\u00f1\u00e7\u00e5\u00e6\u00f8\u00f0\u00fe"
         "\u0153\u00ff\u00c5\u00c6\u00d8\u00d0\u00de"
         "\u03b1\u03b2\u03b3\u03b4\u03b5\u03b6\u03b7\u03b8\u03bb\u03bc\u03bd"
         "\u03be\u03c0\u03c1\u03c3\u03c4\u03c6\u03c7\u03c8\u03c9\u0394\u03a3\u03a9"
         "\u0416\u0426\u0427\u0428\u0429\u042a\u042b\u042c\u042d\u042e\u042f"
         "\u0436\u0446\u0447\u0448\u0449\u044a\u044b\u044c\u044d\u044e\u044f"
         "\u2160\u2161\u2162\u2163\u2164\u2165\u2166\u2167\u2168\u2169"
         "0123456789ABCDEFabcdef#$%&@!?/\\|~^`[]{}<>")


def pick_cjk_font():
    """中文走宋体：小字号下它本身是点阵渲染，跟英文的 Terminal 搭在一起才对味"""
    for fam in ("宋体", "SimSun", "新宋体", "NSimSun", "微软雅黑"):
        try:
            f = tkfont.Font(family=fam, size=12)
            if f.actual("family"):
                return fam
        except Exception:
            continue
    return "宋体"


def _beep_loop(stop):
    """蜂鸣：走系统 Beep，专门给假蓝屏配的那种滴滴声"""
    try:
        import winsound
    except Exception:
        return
    while not stop():
        try:
            winsound.Beep(random.choice([520, 620, 740, 880]), 90)
        except Exception:
            return
        time.sleep(random.uniform(0.45, 0.9))


def fake_upgrade_screen(root):
    """假装把系统升级成 Windows 3.1：安装向导 -> 关机 -> 黑屏 -> 自检 ->
    Microsoft 开屏 -> 3.1 风格的蓝屏乱码。全是画出来的，ESC 或回车随时退出。"""
    DOS = pick_dos_font()
    CJK = pick_cjk_font()
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1366, 768
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")

    st = {"stop": False, "step": 0, "beep": False}
    tmpdir = tempfile.gettempdir()
    tmpn = [0]

    def clear_stage():
        for c in win.winfo_children():
            try:
                c.destroy()
            except Exception:
                pass

    def close_all(_e=None):
        if st["stop"]:
            return
        st["stop"] = True
        st["beep"] = False
        try:
            win.destroy()
        except Exception:
            pass
        set_status("升级演示结束 · 什么都没装，也没关机")

    def make_bmp(text, cw, ch):
        tmpn[0] += 1
        p = os.path.join(tmpdir, "_67up%d.xbm" % tmpn[0])
        _bsod_xbm(p, text, cw, 16 * ch, ch)
        return tk.BitmapImage(file=p, foreground="#ffffff",
                              background="#0000aa", master=root)

    def mkimg(parent, text, fg="#ffffff", bg="#0000a8", scale=1, pad=None):
        bm = tk.BitmapImage(data=xbm_text(text, scale), foreground=fg,
                            background=bg, master=root)
        lab = tk.Label(parent, image=bm, bg=bg, bd=0, highlightthickness=0)
        lab._bm = bm                       # 不留引用图就没了
        return lab

    def setimg(lab, text, fg="#ffffff", scale=1):
        bg = lab.cget("bg")
        bm = tk.BitmapImage(data=xbm_text(text, scale), foreground=fg,
                            background=bg, master=root)
        lab.configure(image=bm)
        lab._bm = bm

    def btn(parent, text, cmd, width=14, state="normal"):
        bm = tk.BitmapImage(data=xbm_text(text, 1), foreground="#000000",
                            background="#c0c0c0", master=root)
        b = tk.Button(parent, image=bm, bg="#c0c0c0", relief="raised", bd=2,
                      state=state, cursor="hand2", activebackground="#a8a8a8",
                      command=cmd, padx=10, pady=4)
        b._bm = bm
        return b

    # ---------- 阶段 1：安装向导 ----------
    def stage1():
        clear_stage()
        st["step"] = 0
        win.configure(bg="#000000")
        dlg = tk.Frame(win, bg="#c0c0c0", bd=2, relief="raised")
        dlg.place(relx=0.5, rely=0.5, anchor="center", width=700, height=470)
        tbar = tk.Frame(dlg, bg="#000080", height=28)
        tbar.pack(fill="x")
        tbar.pack_propagate(False)
        mkimg(tbar, " Windows 3.1 安装程序", "#ffffff", "#000080").pack(
            side="left", fill="y")
        mkimg(tbar, "Windows Setup ", "#b8c4e0", "#000080").pack(
            side="right", fill="y")
        body = tk.Frame(dlg, bg="#0000a8")
        body.pack(fill="both", expand=True, padx=3, pady=3)
        foot = tk.Frame(dlg, bg="#c0c0c0", height=48)
        foot.pack(fill="x")
        foot.pack_propagate(False)

        def put(text, size=10, bold=False, fam=None):
            if not text:
                tk.Frame(body, bg="#0000a8", height=14).pack(anchor="w")
                return
            mkimg(body, text, "#ffffff", "#0000a8", 2 if size >= 16 else 1).pack(
                anchor="w", padx=18, pady=(4 if size >= 16 else 2))

        def next_step():
            st["step"] += 1
            draw()

        def restart():
            stage2()

        def draw():
            if st["stop"]:
                return
            for c in body.winfo_children():
                c.destroy()
            for c in foot.winfo_children():
                c.destroy()
            s = st["step"]
            if s == 0:
                put("Microsoft Windows 3.1", 18, True, DOS)
                put("")
                put("本安装程序将把本机升级到", 10)
                put("Microsoft Windows 3.1 版。", 10)
                put("升级过程中请不要关闭计算机电源。", 10)
                put("")
                put("按「下一步」继续。", 10)
                btn(foot, "下一步 >", next_step).pack(side="right", padx=12, pady=10)
            elif s == 1:
                put("安装目录", 12, True)
                put("")
                put("  C:\\WINDOWS", 11)
                put("")
                put("将保留现有的系统设置和程序组。", 10)
                put("这一版安装大约需要 8 分钟。", 10)
                btn(foot, "下一步 >", next_step).pack(side="right", padx=12, pady=10)
                btn(foot, "< 上一步", lambda: (st.update(step=0), draw())).pack(side="right", padx=4, pady=10)
            elif s == 2:
                put("正在复制文件 ...", 12, True)
                put("")
                holder = tk.Frame(body, bg="#0000a8")
                holder.pack(anchor="w", padx=22, pady=(6, 2))
                outer = tk.Frame(holder, bg="#c0c0c0", bd=2, relief="sunken", width=380, height=22)
                outer.pack()
                outer.pack_propagate(False)
                fill = tk.Frame(outer, bg="#000080", width=0, height=18)
                fill.place(x=2, y=2)
                pct = mkimg(body, "0%", "#ffffff", "#0000a8")
                pct.pack(anchor="w", padx=18)
                files = ["SYSTEM.INI", "WIN.INI", "PROGMAN.EXE", "KRNL386.EXE",
                         "GDI.EXE", "USER.EXE", "WIN.COM", "SETUP.INF"]
                fname = mkimg(body, "", "#a8b8d8", "#0000a8")
                fname.pack(anchor="w", padx=18, pady=(8, 0))
                go = btn(foot, "下一步 >", next_step, state="disabled")
                go.pack(side="right", padx=12, pady=10)

                def tick(p=0):
                    if st["stop"]:
                        return
                    try:
                        fill.place_configure(width=int(376 * p / 100))
                        setimg(pct, "%d%%" % p)
                        setimg(fname, "C:\\WINDOWS\\SYSTEM\\" + files[(p // 13) % len(files)],
                               "#a8b8d8")
                    except Exception:
                        return
                    if p < 100:
                        win.after(110, lambda: tick(min(100, p + random.randint(1, 4))))
                    else:
                        try:
                            setimg(pct, "100%  复制完成")
                            setimg(fname, "共复制 412 个文件", "#a8b8d8")
                            go.config(state="normal")
                        except Exception:
                            pass

                tick()
            else:
                put("安装完成", 16, True)
                put("")
                put("Windows 3.1 已经安装到 C:\\WINDOWS。", 10)
                put("必须重新启动计算机才能完成升级。", 10)
                put("")
                put("取出所有软盘，然后点「重新启动计算机」。", 10)
                btn(foot, "重新启动计算机", restart, width=18).pack(side="right", padx=12, pady=10)

        draw()

    # ---------- 阶段 2：假关机 ----------
    def stage2():
        clear_stage()
        win.configure(bg="#000000")
        lab = mkimg(win, "Windows 正在关机 ...", "#ffffff", "#000000", 2)
        lab.place(relx=0.5, rely=0.44, anchor="center")

        def step2b():
            if st["stop"]:
                return
            try:
                setimg(lab, "现在可以安全地关闭计算机了。", "#ffffff", 1)
            except Exception:
                pass
            win.after(2200, stage3)

        win.after(2000, step2b)

    # ---------- 阶段 3：黑屏 ----------
    def stage3():
        clear_stage()
        win.configure(bg="#000000")
        win.after(1500, stage4)

    # ---------- 阶段 4：开机自检 ----------
    def stage4():
        clear_stage()
        win.configure(bg="#000000")
        box = tk.Frame(win, bg="#000000")
        box.place(x=46, y=34)
        lines = [
            "AMIBIOS (C) 1992 American Megatrends Inc.",
            "BIOS Version 1.00.03.CS0",
            "",
            "Pentium-S CPU at 133MHz",
            "Memory Test :  16384K OK",
            "",
            "Detecting IDE Primary Master   ... WDC AC21600H",
            "Detecting IDE Primary Slave    ... None",
            "Detecting IDE Secondary Master ... CD-ROM 4X",
            "Detecting IDE Secondary Slave  ... None",
            "",
            "Starting MS-DOS...",
            "",
            "HIMEM: DOS XMS Driver, Version 2.77 - 07/27/94",
            "XMS Specification Version 3.0",
            "",
            "C:\\>WIN",
        ]

        def add(i=0):
            if st["stop"]:
                return
            if i >= len(lines):
                win.after(600, logo)
                return
            mkimg(box, lines[i], "#c8c8c8", "#000000").pack(anchor="w")
            win.after(230, lambda: add(i + 1))

        def logo():
            if st["stop"]:
                return
            clear_stage()
            win.configure(bg="#0000aa")
            try:
                m = make_bmp("Microsoft", 48, 4)
                w31 = make_bmp("Windows 3.1", 24, 2)
                tk.Label(win, image=m, bd=0, bg="#0000aa").place(
                    relx=0.5, rely=0.36, anchor="center")
                tk.Label(win, image=w31, bd=0, bg="#0000aa").place(
                    relx=0.5, rely=0.52, anchor="center")
                win._up_refs = (m, w31)
            except Exception:
                tk.Label(win, text="Microsoft\nWindows 3.1", font=(DOS, 28, "bold"),
                         bg="#0000aa", fg="#ffffff").place(relx=0.5, rely=0.42, anchor="center")
            win.after(1700, stage5)

        add()

    # ---------- 阶段 5：3.1 风格蓝屏 + 乱码 + 蜂鸣 ----------
    def stage5():
        clear_stage()
        win.configure(bg="#0000aa")
        try:
            m = make_bmp("Microsoft", 34, 3)
            tk.Label(win, image=m, bd=0, bg="#0000aa").place(x=40, y=24)
            win._up_refs2 = (m,)
        except Exception:
            tk.Label(win, text="Microsoft", font=(DOS, 30, "bold"), bg="#0000aa",
                     fg="#ffffff").place(x=40, y=24)
        tk.Frame(win, bg="#ffffff", height=2).place(x=40, y=100, width=sw - 80)

        head_lines = [
            "Windows 3.1", "",
            "A fatal exception 0E has occurred at 0028:C0011E36 in VXD",
            "VMM(01) + 00010E36. The current application will be terminated.", "",
            "*  Press any key to terminate the current application.",
            "*  Press CTRL+ALT+DEL again to restart your computer. You will",
            "   lose any unsaved information in all applications.",
        ]
        hy = 112
        for ln in head_lines:
            if ln:
                mkimg(win, ln, "#ffffff", "#0000aa").place(x=40, y=hy)
            hy += 18

        top = 286
        wpx = sw - 76
        hpx = sh - top - 44
        cv = tk.Canvas(win, bg="#0000aa", highlightthickness=0, bd=0)
        cv.place(x=38, y=top, width=wpx, height=hpx)
        lh_ = 18
        nmax = wpx // 24
        rows = []

        def make_line(y):
            n = random.randint(int(nmax * 0.55), nmax)
            txtline = "".join(random.choice(NOISE) for _ in range(n))
            r = random.random()
            col = ("#ff5050" if r < 0.05 else
                   "#55ff88" if r < 0.09 else
                   "#8890c0" if r < 0.42 else "#d8dcff")
            bm = tk.BitmapImage(data=xbm_text(txtline, 1), foreground=col,
                                background="#0000aa", master=root)
            iid = cv.create_image(0, y, anchor="nw", image=bm)
            rows.append([y, bm, iid])

        st["beep"] = True
        try:
            threading.Thread(target=_beep_loop,
                             args=(lambda: st["stop"] or not st["beep"],),
                             daemon=True).start()
        except Exception:
            pass

        yy = 0
        while yy + 16 <= hpx:
            make_line(yy)
            yy += lh_

        def roll(n=0):
            if st["stop"]:
                return
            try:
                pulls = 2 if (n and n % 13 == 0) else 1    # 偶尔一口气刷两行
                for _ in range(pulls):
                    cv.move("all", 0, -lh_)                # 整行一跳，不做逐像素平移
                    for r in rows:
                        r[0] -= lh_
                    while rows and rows[0][0] <= -lh_:
                        cv.delete(rows[0][2])
                        rows.pop(0)
                    tail = rows[-1][0] if rows else -lh_
                    while tail + lh_ <= hpx:
                        tail += lh_
                        make_line(tail)
            except Exception:
                return
            if n and n % 23 == 0:
                gap = 380                                   # 老机器该卡一下了
            elif random.random() < 0.18:
                gap = 75                                    # 憋久了猛吐一行
            else:
                gap = random.choice((115, 130, 145, 165, 190))
            win.after(gap, lambda: roll(n + 1))

        roll()

        mkimg(win, "模拟 · ESC 或回车退出", "#8a8ae0", "#0000aa").place(
            relx=1.0, rely=1.0, anchor="se", x=-14, y=-12)

    for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
        win.bind(seq, close_all)
    win.protocol("WM_DELETE_WINDOW", close_all)
    win.focus_force()
    stage1()


def _center_win(win, w, h):
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    win.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 2)))


def fake_root_bounce(root, on_unlock):
    """删完之后的全屏：删除界面整个清掉，只剩两块字在黑底上撞来撞去，
    碰边就反弹。底下提示按 ESC 或回车解锁。"""
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")

    cv = tk.Canvas(win, bg="#000000", highlightthickness=0, bd=0,
                   width=sw, height=sh)
    cv.pack(fill="both", expand=True)

    lines = [("哪有小孩天天哭，哪有努力天天输", "#ff3b30", 34, 5.0, 3.4),
             ("ROOT 失败小辣条，加频道获取密码解锁", "#2f9bff", 27, -3.6, -4.6)]
    items = []
    for i, (t, col, sz, vx, vy) in enumerate(lines):
        x0 = float(70 + i * 210)
        y0 = float(110 + i * 230)
        tid = cv.create_text(x0, y0, text=t, anchor="nw", fill=col,
                             font=("微软雅黑", sz, "bold"))
        try:
            cv.update_idletasks()
            b = cv.bbox(tid)
        except Exception:
            b = None
        if b:
            w, h = max(1, b[2] - b[0]), max(1, b[3] - b[1])
        else:
            w, h = len(t) * sz, sz + 12
        items.append({"id": tid, "w": w, "h": h, "x": x0, "y": y0,
                      "vx": vx, "vy": vy})

    state = {"stop": False}
    BOTTOM = 64                      # 底部留给提示条的位置

    def tick():
        if state["stop"]:
            return
        for it in items:
            it["x"] += it["vx"]
            it["y"] += it["vy"]
            if it["x"] <= 0:
                it["x"] = 0.0
                it["vx"] = abs(it["vx"])
            elif it["x"] + it["w"] >= sw:
                it["x"] = float(max(0, sw - it["w"]))
                it["vx"] = -abs(it["vx"])
            if it["y"] <= 0:
                it["y"] = 0.0
                it["vy"] = abs(it["vy"])
            elif it["y"] + it["h"] >= sh - BOTTOM:
                it["y"] = float(max(0, sh - BOTTOM - it["h"]))
                it["vy"] = -abs(it["vy"])
            try:
                cv.coords(it["id"], it["x"], it["y"])
            except Exception:
                return
        win.after(16, tick)

    cv.create_text(sw // 2, sh - 30, text="按 ESC 或回车解锁", fill="#6a6a72",
                   font=("微软雅黑", 12))

    def close(_e=None):
        if state["stop"]:
            return
        state["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass
        on_unlock()

    for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
        win.bind(seq, close)
    win.protocol("WM_DELETE_WINDOW", close)
    win.focus_force()
    tick()


def fake_root_screen(root):
    """一键 root 大师：一个正经窗口，点一下就转圈，5 秒后必失败。
    失败之后接一段假的删除系统，删完弹那句经典的「哪有小孩天天哭」，
    按 ESC 或回车弹密码框，密码是 cgj9。
    从头到尾只画界面，不删文件、不提权。"""
    ROOT_PWD = "cgj9"
    state = {"stop": False, "joke": False}

    # ---------------- 1. 一键 root 大师 ----------------
    win = tk.Toplevel(root)
    win.title("一键 root 大师")
    win.configure(bg="#12141a")
    win.resizable(False, False)
    _center_win(win, 520, 372)
    try:
        win.attributes("-topmost", True)
    except Exception:
        pass

    top = tk.Frame(win, bg="#0e7c46", height=52)
    top.pack(fill="x")
    top.pack_propagate(False)
    tk.Label(top, text="  ROOT MASTER  PRO", bg="#0e7c46", fg="#d6ffe8",
             font=("微软雅黑", 13, "bold")).pack(side="left", pady=12)
    tk.Label(top, text="v9.9.9 尊享版  ", bg="#0e7c46", fg="#8fd9b3",
             font=("微软雅黑", 8)).pack(side="right", pady=16)

    tk.Label(win, text="一键 root 大师", bg="#12141a", fg="#f2f6f4",
             font=("微软雅黑", 24, "bold")).pack(pady=(24, 6))
    tk.Label(win, text="支持全机型 · 深度授权 · 一键搞定", bg="#12141a",
             fg="#6b7a72", font=("微软雅黑", 9)).pack()

    stat = tk.Label(win, text="设备已连接，可以开始", bg="#12141a", fg="#8d9a94",
                    font=("微软雅黑", 11))
    stat.pack(pady=(22, 10))

    bar_bg = tk.Frame(win, bg="#1e2329", height=12, width=380)
    bar_bg.pack()
    bar_bg.pack_propagate(False)
    bar = tk.Frame(bar_bg, bg="#22c55e", height=12)
    bar.place(x=0, y=0, relheight=1, relwidth=0)

    btn = tk.Button(win, text="开始 ROOT", font=("微软雅黑", 14, "bold"),
                    bg="#0e7c46", fg="#ffffff", activebackground="#0a6b3c",
                    activeforeground="#ffffff", relief="flat", bd=0,
                    cursor="hand2", width=18)
    btn.pack(pady=20)
    tk.Label(win, text="点一下就好，全程不用你动手", bg="#12141a", fg="#4a5550",
             font=("微软雅黑", 8)).pack()

    # ---------------- 2. 点 root ----------------
    def do_root():
        if state["stop"]:
            return
        btn.config(state="disabled", text="正在 ROOT ...", bg="#1e2329", fg="#7e8b85")
        stat.config(text="正在获取最高权限，请稍候 ...", fg="#e0a33a")
        p = {"v": 0.0}

        def step():
            if state["stop"]:
                return
            p["v"] = min(96.0, p["v"] + random.uniform(2, 7))
            try:
                bar.place_configure(relwidth=p["v"] / 100.0)
            except Exception:
                return
            if p["v"] < 96.0:
                win.after(140, step)

        step()
        win.after(5000, fail)

    def fail():
        if state["stop"]:
            return
        try:
            bar.place_configure(relwidth=1.0)
            bar.config(bg="#e33b3b")
            stat.config(text="ROOT 失败：设备拒绝访问（错误码 0x80070005）", fg="#ff5a5a")
            btn.config(text="ROOT 失败", bg="#3a1f1f", fg="#c96a6a")
        except Exception:
            pass
        win.after(1500, go_delete)

    def go_delete():
        if state["stop"]:
            return
        try:
            win.destroy()
        except Exception:
            pass
        set_status("一键 root · 假的删除界面（一个文件都不会删）")
        fake_delete_screen(root, show_bounce, show_bounce)

    btn.config(command=do_root)

    def close_main(_e=None):
        state["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass

    win.bind("<Escape>", close_main)
    win.protocol("WM_DELETE_WINDOW", close_main)

    # ---------------- 3. 删除界面清掉，两句词满屏弹 ----------------
    def show_bounce():
        if state["stop"] or state["joke"]:
            return
        state["joke"] = True
        fake_root_bounce(root, ask_pwd)

    # ---------------- 4. 密码框 ----------------
    def ask_pwd():
        if state["stop"]:
            return
        d = tk.Toplevel(root)
        d.title("解锁")
        d.configure(bg="#f0f0f0")
        d.resizable(False, False)
        _center_win(d, 440, 236)
        try:
            d.attributes("-topmost", True)
        except Exception:
            pass

        tk.Label(d, text="请输入解锁密码", bg="#f0f0f0", fg="#111111",
                 font=("微软雅黑", 12, "bold")).pack(pady=(24, 12))
        ent = tk.Entry(d, show="*", font=("微软雅黑", 13), width=18,
                       relief="sunken", bd=2, justify="center")
        ent.pack()
        tip = tk.Label(d, text="提示：密码是作者名", bg="#f0f0f0",
                       fg="#8a8a8a", font=("微软雅黑", 9))
        tip.pack(pady=(14, 4))

        row = tk.Frame(d, bg="#f0f0f0")
        row.pack(pady=8)

        def close(ok):
            try:
                d.destroy()
            except Exception:
                pass
            if ok:
                set_status("一键 root 结束 · 密码对了，可这世上本来就没有一键 root")
            else:
                set_status("一键 root 结束 · 什么都没发生")

        def submit(_e=None):
            if ent.get().strip().lower() == ROOT_PWD:
                close(True)
            else:
                tip.config(text="密码不对。提示：密码是作者名", fg="#d32f2f")
                ent.select_range(0, "end")
                ent.focus_set()

        tk.Button(row, text="解 锁", font=("微软雅黑", 10, "bold"), width=9,
                  bg="#0e7c46", fg="#ffffff", relief="flat", cursor="hand2",
                  command=submit).pack(side="left", padx=8)
        tk.Button(row, text="取 消", font=("微软雅黑", 10), width=9,
                  bg="#dcdcdc", fg="#333333", relief="flat", cursor="hand2",
                  command=lambda: close(False)).pack(side="left", padx=8)
        ent.bind("<Return>", submit)
        d.protocol("WM_DELETE_WINDOW", lambda: close(False))
        d.focus_force()
        ent.focus_set()


def move_console_window(pid, x, y, w, h):
    """把某个进程的控制台窗口挪到指定位置，四个窗口拼成四宫格不重叠"""
    try:
        u32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        hits = []

        def cb(hwnd, lparam):
            p = ctypes.c_ulong(0)
            try:
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            except Exception:
                return True
            if int(p.value) == int(pid):
                buf = ctypes.create_unicode_buffer(64)
                try:
                    u32.GetClassNameW(hwnd, buf, 64)
                except Exception:
                    return True
                if buf.value == "ConsoleWindowClass":
                    hits.append(hwnd)
                    return False
            return True

        u32.EnumWindows(WNDENUMPROC(cb), 0)
        for hwnd in hits:
            u32.SetWindowPos(ctypes.c_void_p(hwnd), 0, int(x), int(y),
                             int(w), int(h), 0x0040)
        return bool(hits)
    except Exception:
        return False


def spawn_scanners(root, done):
    """四个 cmd 同时假扫盘，窗口排成四宫格"""
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1280, 720
    qw = sw // 2
    qh = sh // 2
    pos = [(0, 0), (qw, 0), (0, qh), (qw, qh)]
    disks = ["C", "D", "E", "F"]
    subs = ["Windows\\System32\\drivers", "Windows\\System32", "Program Files",
            "Users", "Windows\\WinSxS", "Windows\\SysWOW64"]
    tmp = tempfile.gettempdir()
    procs = []
    for i, d in enumerate(disks):
        bat = os.path.join(tmp, "_67scan%d.bat" % i)
        rows = ["@echo off", "title 磁盘检查 - %s:" % d, "color 0a",
                "echo 扫描 %s: 正在建立索引..." % d]
        for _ in range(14):
            for _ in range(3):
                rows.append("echo   正在扫描 %s:\\%s\\%s" % (
                    d, random.choice(subs),
                    random.choice(["dll", "sys", "exe", "dat", "log"])))
            rows.append("ping -n 2 127.0.0.1 >nul")     # 约 1 秒延迟，localhost 稳
        rows.append("echo 扫描完成：发现 0 个问题")
        rows.append("ping -n 6 127.0.0.1 >nul")         # 结果停 5 秒再关
        rows.append("exit")
        try:
            with io.open(bat, "w", encoding="mbcs", errors="ignore") as f:
                f.write("\r\n".join(rows))
        except Exception:
            continue
        try:
            procs.append(subprocess.Popen([sys_exe("cmd.exe"), "/c", bat],
                                          creationflags=0x00000010))
        except Exception:
            pass

    def place():
        for i, p in enumerate(procs):
            x, y = pos[i % 4]
            move_console_window(p.pid, x, y, qw, qh)

    root.after(800, place)
    t0 = time.time()

    def wait():
        alive = []
        for p in procs:
            try:
                if p.poll() is None:
                    alive.append(p)
            except Exception:
                pass
        if alive and time.time() - t0 < 26:
            root.after(400, wait)
            return
        for p in procs:
            try:
                if p.poll() is None:
                    p.kill()
            except Exception:
                pass
        done()

    root.after(1500, wait)


def fake_delete_screen(root, on_finish, on_abort=None):
    """假的删除界面：进度跑完回调 on_finish，ESC / 回车提前关掉时回调 on_abort"""
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")

    tk.Label(win, text="正在删除  C:\\Windows\\System32", font=("微软雅黑", 20, "bold"),
             bg="#000000", fg="#ff3b30").pack(pady=(34, 4))
    tk.Label(win, text="请勿关闭电源", font=("微软雅黑", 10),
             bg="#000000", fg="#888888").pack()
    txt = tk.Text(win, bg="#000000", fg="#b9c6d2", font=("Consolas", 10),
                 relief="flat", bd=0, height=18)
    txt.pack(fill="both", expand=True, padx=60, pady=(10, 6))
    bar_bg = tk.Frame(win, bg="#242424", height=16)
    bar_bg.pack(fill="x", padx=60)
    bar = tk.Frame(bar_bg, bg="#ff3b30", height=16)
    bar.place(x=0, y=0, relheight=1, relwidth=0)
    lab = tk.Label(win, text="0%", font=("微软雅黑", 13, "bold"),
                   bg="#000000", fg="#ffffff")
    lab.pack(pady=8)
    tk.Label(win, text="（这是假的，一个文件都不会删 · 按 ESC 或回车可关掉）",
             font=("微软雅黑", 9), bg="#000000", fg="#555555").pack(pady=(0, 24))

    st = {"p": 0.0, "stop": False}

    names = ["ntoskrnl.exe", "hal.dll", "win32k.sys", "ntdll.dll", "kernel32.dll",
             "user32.dll", "gdi32.dll", "advapi32.dll", "shell32.dll", "csrss.exe",
             "smss.exe", "lsass.exe", "services.exe", "winlogon.exe", "explorer.exe"]

    def tick():
        if st["stop"]:
            return
        st["p"] += random.uniform(0.004, 0.014)
        if st["p"] > 1:
            st["p"] = 1.0
        for _ in range(random.randint(2, 5)):
            sub = random.choice(["drivers", "config", "catroot", "spool", "wbem"])
            nm = random.choice(names)
            txt.insert("end", "删除 %s\\%s\\%s  OK\n" % (
                random.choice(["C:\\Windows\\System32", "C:\\Windows\\SysWOW64",
                               "C:\\Windows\\winsxs"]), sub, nm))
        txt.see("end")
        try:
            bar.place_configure(relwidth=st["p"])
        except Exception:
            pass
        lab.config(text="%d%%" % int(st["p"] * 100))
        if st["p"] >= 1.0:
            root.after(700, finish)
            return
        win.after(random.randint(50, 110), tick)

    def close_now():
        st["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass
        set_status("假删除已中断 · 什么都没发生")
        if on_abort is not None:
            on_abort()

    def finish():
        st["stop"] = True
        try:
            win.destroy()
        except Exception:
            pass
        on_finish()

    for seq in ("<Escape>", "<Return>", "<KP_Enter>"):
        win.bind(seq, lambda e: close_now())
    win.protocol("WM_DELETE_WINDOW", close_now)
    tick()


def do_reboot():
    """真的重启：给 5 秒缓冲，反悔可以 shutdown /a"""
    try:
        subprocess.Popen([sys_exe("shutdown.exe"), "/r", "/t", "5",
                          "/c", "67工具箱：模拟删除完成，系统即将重启"])
    except Exception:
        try:
            os.system("shutdown /r /t 5")
        except Exception:
            pass


def reboot_countdown(root):
    """重启前最后 5 秒，ESC 可以取消"""
    win = tk.Toplevel(root)
    try:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
    except Exception:
        pass
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    win.geometry("%dx%d+0+0" % (sw, sh))
    win.configure(bg="#000000")
    box = tk.Frame(win, bg="#000000")
    box.place(relx=0.5, rely=0.45, anchor="center")
    tk.Label(box, text="系统将在", font=("微软雅黑", 20), bg="#000000",
             fg="#ffffff").pack()
    num = tk.Label(box, text="5", font=("微软雅黑", 72, "bold"), bg="#000000",
                   fg="#ff3b30")
    num.pack(pady=6)
    tk.Label(box, text="秒后重启 · 按 ESC 取消（取消后不会重启）",
             font=("微软雅黑", 11), bg="#000000", fg="#888888").pack()
    st = {"n": 5, "off": False}

    def cancel():
        st["off"] = True
        try:
            win.destroy()
        except Exception:
            pass
        set_status("已取消重启 · 电脑不会重启")

    def step():
        if st["off"]:
            return
        st["n"] -= 1
        if st["n"] <= 0:
            try:
                win.destroy()
            except Exception:
                pass
            do_reboot()
            return
        num.config(text=str(st["n"]))
        root.after(1000, step)

    win.bind("<Escape>", lambda e: cancel())
    win.bind("<Return>", lambda e: cancel())
    win.bind("<KP_Enter>", lambda e: cancel())
    win.protocol("WM_DELETE_WINDOW", cancel)
    root.after(1000, step)


# ===== 可勾选「下次不再显示」的确认框 =====
# 只给"每次都要点一遍"的重复提醒挂勾选框；带关键信息的（安装包说明、未完成任务退出）不挂
WARN_DEFS = {
    "mem": "内存清理（强关高占用进程）",
    "user": "用户分裂（新建 3 个本地账号）",
    "disk": "生成虚假磁盘快捷方式",
    "temp": "清理 Temp 与回收站",
    "game": "游戏首次加载的等待提示",
    "url": "网址大全的跳转提示",
}


def cfg_get(key, default=""):
    cfg = CONFIG.get("cfg")
    if cfg is None:
        return default
    try:
        return cfg.get("Settings", key, fallback=default)
    except Exception:
        return default


def cfg_set(key, value):
    cfg = CONFIG.get("cfg")
    path = CONFIG.get("file")
    if cfg is None:
        return
    try:
        if not cfg.has_section("Settings"):
            cfg.add_section("Settings")
        cfg.set("Settings", key, str(value))
        if path:
            with open(path, "w", encoding="utf-8") as f:
                cfg.write(f)
    except Exception:
        pass


def warn_hidden(key):
    return cfg_get("skip_" + key, "no") == "yes"


def set_warn_hidden(key, hidden=True):
    cfg_set("skip_" + key, "yes" if hidden else "no")


def warn_hidden_list():
    return [k for k in WARN_DEFS if warn_hidden(k)]


def ask_warn(title, msg, key=None, danger=True, yes="继续", no="取消",
             parent=None, skip_tip=None):
    """带「下次不再显示」勾选的自定义确认框。返回 True 表示继续。
    key 为空时不显示勾选框（那种必须每次都确认的）。"""
    if key and warn_hidden(key):
        return True
    if parent is None:
        parent = root_window()
    try:
        dlg = tk.Toplevel(parent) if parent is not None else tk.Toplevel()
    except Exception:
        return messagebox.askyesno(title, msg)

    th = THEMES[THEME["cur"]]
    res = {"ok": False}
    dlg.title(title)
    dlg.configure(bg=th["win"])
    dlg.resizable(False, False)
    try:
        if parent is not None and parent.winfo_viewable():
            dlg.transient(parent)
    except Exception:
        pass

    body = tk.Frame(dlg, bg=th["win"])
    body.pack(fill="both", expand=True, padx=20, pady=(16, 6))
    tk.Label(body, text=msg, font=("微软雅黑", 10), justify="left", wraplength=420,
             bg=th["win"], fg=th["text"]).pack(anchor="w")

    skip_var = tk.BooleanVar(value=False)
    if key:
        tk.Checkbutton(body, text="下次不再显示这个提醒（设置 → 恢复被隐藏的提醒）",
                       variable=skip_var, bg=th["win"], fg=th["dim"],
                       activebackground=th["win"], activeforeground=th["text"],
                       selectcolor=th["panel"], font=("微软雅黑", 9),
                       anchor="w", cursor="hand2").pack(fill="x", pady=(12, 0))

    row = tk.Frame(dlg, bg=th["win"])
    row.pack(fill="x", padx=20, pady=(6, 16))

    def close(ok):
        res["ok"] = ok
        hid = False
        if ok and key and skip_var.get():
            set_warn_hidden(key, True)
            hid = True
        try:
            dlg.grab_release()
        except Exception:
            pass
        dlg.destroy()
        if hid and skip_tip:          # 先关掉确认框，再单独提示一次影响范围
            try:
                messagebox.showinfo("已屏蔽提醒", skip_tip, parent=parent)
            except Exception:
                pass

    bg_yes = "#c62828" if danger else th["nav_cur"]
    btn_yes = tk.Button(row, text=yes, command=lambda: close(True), width=10,
                        font=("微软雅黑", 10, "bold"), bg=bg_yes, fg="#ffffff",
                        activebackground=bg_yes, activeforeground="#ffffff",
                        relief="flat", cursor="hand2")
    btn_yes.pack(side="right")
    btn_no = tk.Button(row, text=no, command=lambda: close(False), width=10,
                       font=("微软雅黑", 10), bg=th["btn"], fg=th["btn_fg"],
                       activebackground=th["nav"], activeforeground=th["nav_fg"],
                       relief="flat", cursor="hand2")
    btn_no.pack(side="right", padx=(0, 8))

    dlg.bind("<Return>", lambda e: close(True))
    dlg.bind("<Escape>", lambda e: close(False))
    dlg.protocol("WM_DELETE_WINDOW", lambda: close(False))

    dlg.update_idletasks()
    w, h = dlg.winfo_width(), dlg.winfo_height()
    try:
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
    except Exception:
        pw = ph = 0
        px = py = 0
    if pw > 1 and ph > 1:
        x = px + (pw - w) // 2
        y = py + (ph - h) // 3
    else:
        x = (dlg.winfo_screenwidth() - w) // 2
        y = (dlg.winfo_screenheight() - h) // 3
    dlg.geometry("+%d+%d" % (max(0, x), max(0, y)))

    try:
        dlg.grab_set()
        dlg.lift()
        (btn_no if danger else btn_yes).focus_set()
        dlg.focus_force()
        dlg.wait_window()
    except Exception:
        pass
    return res["ok"]


def restore_warns():
    """设置里的一键找回：把被"下次不再显示"隐藏掉的提醒全部恢复"""
    hidden = warn_hidden_list()
    if not hidden:
        messagebox.showinfo("提醒设置", "现在没有任何被隐藏的提醒，所有警告都会正常弹出。")
        return
    names = "\n".join("· " + WARN_DEFS[k] for k in hidden)
    if not messagebox.askyesno("恢复提醒",
                               "下面这些提醒目前是静音的：\n\n%s\n\n要把它们全部恢复成每次都弹吗？" % names):
        return
    for k in hidden:
        set_warn_hidden(k, False)
    set_status("已恢复 %d 条被隐藏的提醒" % len(hidden))
    messagebox.showinfo("已恢复", "已恢复 %d 条提醒，下次操作会重新弹窗。" % len(hidden))


def run_game(folder_name, exe_name, title):
    path = os.path.join(EXE_DIR, "Games", folder_name, exe_name)
    if not os.path.exists(path):
        set_status("缺少文件：" + path)
        messagebox.showwarning("缺失",
                               "未找到 %s\n\n应该放在：\nGames\\%s\\%s\n\n"
                               "检查一下文件夹名有没有打错、exe 有没有被改名成 %s.exe.exe"
                               % (exe_name, folder_name, exe_name, exe_name.rsplit(".", 1)[0]))
        return
    if not ask_warn("启动",
                    "启动 %s？\n\n首次运行要加载游戏资源，可能需要 1-3 分钟，\n"
                    "期间没有窗口弹出是正常的，请不要重复点击。" % title,
                    key="game", danger=False, yes="启动"):
        return
    try:
        subprocess.Popen([path], cwd=os.path.dirname(path))
        set_status("已启动：" + title + "（首次加载可能较慢）")
        flash_tip(root_window(), "正在启动：%s\n\n首次加载可能需要 1-3 分钟，请耐心等待。\n"
                                 "任务栏出现新窗口前不要重复点击。" % title, 9000)
    except OSError as e:
        set_status("启动失败：" + title)
        messagebox.showerror("启动失败",
                             "%s 无法启动：\n%s\n\n"
                             "常见原因：\n"
                             "1. 文件损坏或不是真正的 exe（比如 bat 改名成 exe）\n"
                             "2. 缺少运行库（.NET 4.8 / VC++ / DirectX 9）\n"
                             "3. 被杀毒软件拦截，去安全软件里加信任\n"
                             "4. 程序路径太深或含特殊字符" % (title, e))
    except Exception as e:
        set_status("启动失败：" + title)
        messagebox.showerror("启动失败", "%s 无法启动：\n%s" % (title, e))


def run_pack(exe_name, title, hint=""):
    path = os.path.join(EXE_DIR, "Packs", exe_name)
    msg = "运行 %s？" % title
    if hint:
        msg += "\n\n" + hint
    if not messagebox.askyesno("确认", msg):
        return
    if not os.path.exists(path):
        set_status("缺少文件：" + path)
        messagebox.showwarning("缺失",
                               "未找到 %s\n\n应该放在：\nPacks\\%s" % (exe_name, exe_name))
        return
    try:
        # 工作目录设在 Packs：部分安装器/自解压包依赖"当前目录"找同目录文件，这样最稳
        if path.lower().endswith(('.bat', '.cmd')):
            # 不拼字符串、不走 shell，路径里有 & 或引号也不会出事
            subprocess.Popen([sys_exe("cmd.exe"), "/c", path],
                             cwd=os.path.dirname(path))
        else:
            subprocess.Popen([path], cwd=os.path.dirname(path))
        set_status("正在运行：" + title)
        flash_tip(root_window(), "正在运行：%s\n\n安装程序会自己弹窗，跟着提示点就行。"
                                 "\n如果半分钟没反应，多半是被杀毒软件拦了。" % title, 8000)
    except OSError as e:
        messagebox.showerror("启动失败",
                             "%s 无法启动：\n%s\n\n"
                             "常见原因：\n"
                             "1. 文件损坏或不是真正的 exe（比如 bat 改名）\n"
                             "2. 缺少运行库（.NET / VC++）\n"
                             "3. 被安全软件拦截" % (title, e))
    except Exception as e:
        messagebox.showerror("启动失败", "%s 无法启动：\n%s" % (title, e))


GITHUB_URL = "https://github.com/cgj9"


def detect_windows_version():
    """检测系统版本，返回 (是否 Win7 系列, 可读描述)"""
    try:
        v = sys.getwindowsversion()
    except Exception:
        return False, "无法识别（不是 Windows 系统）"
    major, minor, build = v.major, v.minor, v.build
    sp = (getattr(v, "service_pack", "") or "").strip()
    names = {(5, 0): "Windows 2000",
             (5, 1): "Windows XP",
             (5, 2): "Windows XP x64 / Server 2003",
             (6, 0): "Windows Vista / Server 2008",
             (6, 1): "Windows 7 / Server 2008 R2",
             (6, 2): "Windows 8 / Server 2012",
             (6, 3): "Windows 8.1 / Server 2012 R2"}
    if (major, minor) == (10, 0):
        name = "Windows 11" if build >= 22000 else "Windows 10"
    else:
        name = names.get((major, minor), "未知系统")
    arch = os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE", "")
    bits = "64 位" if arch.endswith("64") else "32 位"
    text = "%s（%d.%d.%d%s，%s）" % (name, major, minor, build,
                                    (" " + sp) if sp else "", bits)
    return (major == 6 and minor == 1), text


_ROOT = None      # create_gui 里创建窗口后填进来，给模块级函数用


def open_url(url, title="打开网页"):
    """用系统默认浏览器打开网址；全部失败时把地址给用户手动复制"""
    last = None
    # 先把地址丢进剪贴板，浏览器要是没反应，粘贴就能用
    if _ROOT is not None:
        try:
            _ROOT.clipboard_clear()
            _ROOT.clipboard_append(url)
        except Exception:
            pass
    if os.name == "nt":
        try:
            os.startfile(url)      # 走文件关联，等于在资源管理器里双击这个网址
            set_status("已用浏览器打开：" + url)
            return True
        except Exception as e:
            last = e
    try:
        import webbrowser
        if webbrowser.open(url, new=2):
            set_status("已用浏览器打开：" + url)
            return True
        last = "webbrowser 没有返回成功"
    except Exception as e:
        last = e
    try:
        # 最后兜底：cmd 的 start，路径带 & 也不怕
        subprocess.Popen([sys_exe("cmd.exe"), "/c", "start", "", url])
        set_status("已用浏览器打开：" + url)
        return True
    except Exception as e:
        last = e
    set_status("打开失败：" + url)
    messagebox.showerror(title,
                         "浏览器没能打开：\n%s\n\n"
                         "地址已经复制到剪贴板，直接粘到浏览器地址栏就行：\n%s\n\n"
                         "常见原因：\n"
                         "1. 系统没设置默认浏览器\n"
                         "2. 浏览器装坏了，或被安全软件拦了" % (last, url))
    return False


def open_github():
    return open_url(GITHUB_URL, "打开 GitHub")


def open_tool(cmd, title):
    """Win7 上按绝对路径打开系统组件，.msc / .cpl 走各自的原生入口"""
    sysroot = os.environ.get("SystemRoot", "C:\\Windows")
    sys32 = os.path.join(sysroot, "System32")

    table = {
        "cmd": os.path.join(sys32, "cmd.exe"),
        "powershell": os.path.join(sys32, "WindowsPowerShell", "v1.0", "powershell.exe"),
        "osk": os.path.join(sys32, "osk.exe"),
        "mstsc": os.path.join(sys32, "mstsc.exe"),
        "regedit": os.path.join(sysroot, "regedit.exe"),
        "dxdiag": os.path.join(sys32, "dxdiag.exe"),
        "control.exe": os.path.join(sys32, "control.exe"),
        "sysdm.cpl": os.path.join(sys32, "sysdm.cpl"),
        "eventvwr.msc": os.path.join(sys32, "eventvwr.msc"),
    }
    low = cmd.lower()
    path = table.get(low, cmd)

    if os.path.isabs(path) and not os.path.exists(path):
        set_status("组件缺失：" + path)
        messagebox.showwarning("组件缺失",
                               "找不到：\n%s\n\n"
                               "你的系统可能被精简过，把这个组件删掉了。\n"
                               "这不是工具箱的问题，重装系统或换原版镜像才有。" % path)
        return

    try:
        if low.endswith(".msc"):
            mmc = os.path.join(sys32, "mmc.exe")
            if not os.path.exists(mmc):
                raise OSError("找不到 mmc.exe")
            subprocess.Popen([mmc, path])
        elif low.endswith(".cpl"):
            rundll = os.path.join(sys32, "rundll32.exe")
            subprocess.Popen([rundll, "shell32.dll,Control_RunDLL", path])
        elif low in ("cmd", "powershell"):
            # GUI 程序（-w 打包）没有控制台，必须显式新建一个
            subprocess.Popen([path], cwd=sys32, creationflags=0x00000010)
        else:
            subprocess.Popen([path], cwd=os.path.dirname(path))
        set_status("已打开：" + title)
    except Exception as e:
        set_status("打开失败：" + title)
        messagebox.showerror("打开失败",
                             "%s 打不开：\n%s\n\n"
                             "可能原因：\n"
                             "1. 该组件被精简系统删掉了\n"
                             "2. 被杀毒软件拦截\n"
                             "3. 系统文件损坏" % (title, e))


EULA_ZH = """【 67工具箱 用户使用协议、风险提示与免责声明 】
文档版本：V1.0
生效日期：2024年（自您下载、安装或使用本软件之日起生效）

【第一部分：极度高危风险警告（请务必逐字阅读）】
1. 【光敏性癫痫与心血管疾病严重警告】：本软件内的"炫酷特效"及"整蛊"模块中，包含"屏幕乱闪"、"高频变色"等功能。这些功能会产生极强烈的全屏高频闪烁。如果您或您身边的观看者患有光敏性癫痫、心脏病、高血压、孕妇、老年人，或者任何神经系统/心血管系统疾病，【严禁使用或观看】本软件的任何特效功能！因无视此警告而导致的身体不适、疾病发作、晕厥或任何意外伤害，本软件的开发者（以下简称"开发者"）概不承担任何法律与医疗责任。
2. 【系统级破坏与数据丢失风险】：本软件内置了极高的系统权限（管理员 UAC 提权）。
   - "内存清理"功能：会强制结束后台高内存占用进程，可能导致未保存的文档、代码、聊天记录瞬间丢失。
   - "垃圾清理"功能：会永久删除系统临时文件及清空回收站，被删除的数据无法通过常规手段恢复。
   - "补丁与运行库"功能：专为 Windows 7 定制，若在 Windows 10/11 强行运行，可能导致系统蓝屏、无限重启甚至彻底报废。
   - "整蛊"功能：会修改系统注册表、创建本地用户、在桌面生成海量垃圾文件，可能导致系统账户异常或引发杀毒软件拦截。
   请务必在操作前自行备份重要数据。开发者对任何形式的数据丢失、系统崩溃、硬件损坏不承担任何赔偿。
3. 【严禁在公共或非授权设备上使用】：本软件的"整蛊"及"系统修改"功能严禁在以下场所使用：学校机房、网吧、公司办公电脑、他人私人电脑、服务器等。在公共电脑上使用这些功能可能违反《中华人民共和国网络安全法》或《治安管理处罚法》。一切因违规使用引发的纪律处分、行政处罚、法律纠纷，由使用者自行全额承担，开发者对此不知情且不承担任何连带责任。

【第二部分：最终用户许可协议 (EULA) 】
重要提示：本协议是您（"用户"）与开发者（cgj）之间关于"67工具箱"软件（"本软件"）的法律协议。您一旦下载、安装、复制或使用本软件，即表示您已完全理解并同意接受本协议的所有条款。
1. 【授权与许可范围】：开发者授予您一项个人的、非排他性的、不可转让的、免版税的有限许可，允许您在个人自有设备上安装和使用本软件。您不得将本软件用于任何商业盈利行为（如出售、出租、打包售卖等）。您不得对本软件进行反向工程、反编译、反汇编或试图以其他方式获取本软件的源代码。您不得移除或修改本软件中的任何版权声明。
2. 【用户行为规范】：您承诺仅将本软件用于合法的、个人学习与娱乐目的。您严禁利用本软件从事任何危害国家网络安全、非法侵入他人计算机信息系统、窃取他人隐私、电信诈骗或传播恶意代码的行为。
3. 【"按原样"与"无担保"原则】：本软件按"原样（AS IS）"及"可用（AS AVAILABLE）"的基础提供。开发者明确否认所有明示或暗示的保证，包括但不限于关于适销性、特定用途适用性、无病毒、无中断或不侵权的任何保证。开发者不保证本软件能在所有硬件环境或操作系统上完美运行。
4. 【责任限制条款】：在适用法律允许的最大范围内，开发者在任何情况下（无论基于合同、侵权、过失或其他任何法律理论）均不对因使用或无法使用本软件而产生的任何直接、间接、附带、特殊、惩罚性或后果性的损害（包括但不限于：利润损失、数据丢失、系统损坏、硬件损坏、业务中断、设备变砖、账户被系统封禁等）承担任何赔偿责任。
5. 【第三方软件与组件】：本软件内集成了外部工具调用接口（如运行库、游戏等）。这些第三方软件受其各自版权和许可协议的约束。开发者不对任何第三方软件的合法性、安全性或可用性作出任何承诺。用户因使用第三方软件产生的一切后果由用户自行承担。
6. 【协议更新与最终解释权】：开发者保留在任何时候、不经提前通知的情况下，修改本免责声明及用户协议的权利。修改后的协议在软件内发布即立即生效。开发者对本协议及本软件保留最终解释权。
7. 【法律管辖】：本协议的订立、执行和解释及争议的解决均应适用中华人民共和国法律。若您与开发者发生任何争议，应首先友好协商解决；协商不成的，您同意将争议提交至开发者所在地有管辖权的人民法院诉讼解决。

如果您不同意本协议的任何条款，请立即停止使用并彻底从您的设备中卸载并删除本软件。您继续使用本软件的行为，即代表您无条件接受上述所有条款的约束。

感谢您使用 67 工具箱！祝您使用愉快！"""


def show_agreement(root, on_agree):
    """首次启动：先读完用户协议，勾选同意才能进软件。返回 False 表示拒绝。"""
    state = {"ok": False}
    win = tk.Toplevel(root)
    win.title("用户协议 · 67工具箱")
    win.geometry("780x660")
    win.configure(bg="#1e1e1e")
    # root 这时是 withdraw 状态，挂 transient 会让部分 Win7 上窗口不显示
    try:
        if root is not None and root.winfo_viewable():
            win.transient(root)
    except Exception:
        pass
    win.resizable(False, False)
    win.grab_set()

    tk.Label(win, text="67工具箱 用户使用协议、风险提示与免责声明",
             font=("微软雅黑", 14, "bold"), bg="#1e1e1e", fg="#ff4444").pack(pady=(12, 2))
    tk.Label(win, text="第一次使用必须先看完这份协议。不勾选就无法进入软件。",
             font=("微软雅黑", 9), bg="#1e1e1e", fg="#999999").pack(pady=(0, 8))

    box = tk.Frame(win, bg="#2b2b2b")
    box.pack(fill="both", expand=True, padx=16, pady=(0, 8))
    t = scrolledtext.ScrolledText(box, bg="#151515", fg="#bbbbbb", font=("微软雅黑", 9),
                                  wrap="word", relief="flat", padx=10, pady=8)
    t.pack(fill="both", expand=True, padx=6, pady=6)
    t.insert("1.0", EULA_ZH)
    t.config(state="disabled")

    bar = tk.Frame(win, bg="#1e1e1e")
    bar.pack(fill="x", padx=16, pady=(0, 6))
    hint = tk.Label(bar, text="请把协议往下拉到底再勾选", font=("微软雅黑", 9),
                    bg="#1e1e1e", fg="#ffaa00")
    hint.pack(side="left")

    var = tk.BooleanVar(value=False)
    ok_btn = tk.Button(win, text="我已阅读并同意，进入软件", font=("微软雅黑", 12, "bold"),
                       bg="#005500", fg="white", relief="flat", height=2, state="disabled",
                       disabledforeground="#666666")

    def on_toggle():
        ok_btn.config(state="normal" if var.get() else "disabled")

    def check_scrolled(event=None):
        try:
            # 滚到底（留 1 行余量）才换掉提示
            pos = t.yview()
            if pos[1] >= 0.995:
                hint.config(text="已读到底，可以勾选了", fg="#00cc66")
        except Exception:
            pass

    t.bind("<MouseWheel>", check_scrolled)
    t.bind("<ButtonRelease-1>", check_scrolled)
    t.bind("<KeyRelease>", check_scrolled)
    t.bind("<Configure>", check_scrolled)

    chk = tk.Checkbutton(win, text="我已阅读并同意上述全部条款（含光敏风险、数据丢失风险）",
                         variable=var, command=on_toggle, font=("微软雅黑", 10),
                         bg="#1e1e1e", fg="white", selectcolor="#333333",
                         activebackground="#1e1e1e", activeforeground="white",
                         anchor="w", padx=14)
    chk.pack(fill="x", padx=16, pady=(0, 8))

    def agree():
        if not var.get():
            return
        state["ok"] = True
        win.destroy()
        on_agree()

    def refuse():
        win.destroy()
        try:
            root.destroy()
        except Exception:
            pass

    ok_btn.config(command=agree)
    ok_btn.pack(fill="x", padx=30, pady=(0, 6))
    tk.Button(win, text="不同意，退出", font=("微软雅黑", 9), bg="#3a3a3a", fg="#cccccc",
              relief="flat", command=refuse).pack(pady=(0, 14))
    win.protocol("WM_DELETE_WINDOW", refuse)
    win.update_idletasks()
    win.lift()
    win.focus_force()
    # 这里必须等用户点完再返回：直接返回会让 create_gui 提前 return，
    # 窗口一闪就跟着进程一起没了
    try:
        win.wait_window()
    except Exception:
        pass
    return state




# ==========================================================
#  制作者人员清单：全屏电影字幕，循环滚动，回车关闭
# ==========================================================
CREDITS = [
    ("制作者", "cgj9"),
    ("", ""),
    ("合作伙伴", "秦诗晨"),
    ("", ""),
    ("合作伙伴", "罗梓铭"),
    ("", ""),
    ("合作伙伴", "王宗宝屁"),
]


def show_credits():
    win = tk.Toplevel()
    win.title("制作者人员清单")
    win.configure(bg="#000000")
    try:
        win.attributes("-fullscreen", True)
        win.attributes("-topmost", True)
    except Exception:
        win.geometry("1366x768")

    cv = tk.Canvas(win, bg="#000000", highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)

    hint = tk.Label(win, text="制作者人员清单        按 Enter 键关闭",
                    font=("微软雅黑", 15, "bold"), bg="#000000", fg="#00ff66")
    hint.place(relx=0.5, y=26, anchor="n")

    win.update_idletasks()
    W = win.winfo_screenwidth()
    H = win.winfo_screenheight()

    # 一条字幕块：一屏放不下时靠两条首尾相接实现无缝循环
    block_parts = []
    for role, name in CREDITS:
        if not role:
            block_parts.append("")
        else:
            block_parts.append("%s    %s" % (role, name))
    block = "\n\n".join(block_parts)

    font_credit = ("微软雅黑", 30, "bold")
    items = []
    for k in range(2):
        items.append(cv.create_text(W // 2, H + 400 + k * 900, text=block,
                                    font=font_credit, fill="#ffffff", justify="center"))

    # 量出真实块高，回收位置才算得准
    win.update_idletasks()
    bbox = cv.bbox(items[0])
    block_h = (bbox[3] - bbox[1]) if bbox else 600
    gap = 260
    step = block_h + gap

    cv.coords(items[0], W // 2, H + 60)
    cv.coords(items[1], W // 2, H + 60 + step)

    speed = [2.0]

    def close(event=None):
        try:
            win.destroy()
        except Exception:
            pass

    def tick():
        try:
            for it in items:
                cv.move(it, 0, -speed[0])
            for i in (0, 1):
                y = cv.coords(items[i])[1]
                if y < -block_h - 120:
                    other_y = cv.coords(items[1 - i])[1]
                    cv.coords(items[i], W // 2, other_y + step)
            win.after(40, tick)
        except Exception:
            pass

    win.bind("<Return>", close)
    win.bind("<KP_Enter>", close)
    win.bind("<Escape>", close)
    win.protocol("WM_DELETE_WINDOW", close)
    win.focus_force()
    tick()


# ==========================================================
#  界面配色预设（个性化）
# ==========================================================
THEMES = {
    "经典黑绿": {"win": "#1e1e1e", "panel": "#2b2b2b", "btn": "#333333", "btn_fg": "#ffffff",
             "nav": "#444444", "nav_fg": "#ffffff", "nav_cur": "#00aa00", "accent": "#00ff00",
             "status_bg": "#151515", "status_fg": "#8adf8a", "dim": "#8a8a8a", "text": "#aaaaaa"},
    "深蓝护眼": {"win": "#0b1622", "panel": "#16263a", "btn": "#22364f", "btn_fg": "#e6f0ff",
             "nav": "#2b4767", "nav_fg": "#e6f0ff", "nav_cur": "#1e88e5", "accent": "#4fc3f7",
             "status_bg": "#071018", "status_fg": "#4fc3f7", "dim": "#8fa8c0", "text": "#c3d4e6"},
    "浅色清爽": {"win": "#eceff1", "panel": "#ffffff", "btn": "#dfe6ec", "btn_fg": "#102027",
             "nav": "#cfd8dc", "nav_fg": "#102027", "nav_cur": "#64b5f6", "accent": "#00796b",
             "status_bg": "#dde4e8", "status_fg": "#00695c", "dim": "#607d8b", "text": "#37474f"},
}
THEME = {"cur": "经典黑绿"}


def create_gui():
    global _ROOT
    root = tk.Tk()
    _ROOT = root
    root.geometry("700x690")

    def on_error(exc, val, tb):
        """兜底：任何没预料到的异常都弹窗并落盘，不再静默失败"""
        log_crash("界面回调", exc, val, tb)
        detail = "".join(traceback.format_exception(exc, val, tb))
        messagebox.showerror("程序出错",
                             "这个操作失败了：\n%s\n\n详细信息：\n%s" % (val, detail[-600:]))
    root.report_callback_exception = on_error

    appdata_dir = os.path.join(os.environ.get('APPDATA', EXE_DIR), "67toolbox")
    if not os.path.exists(appdata_dir):
        try:
            os.makedirs(appdata_dir)
        except Exception:
            pass
    config_file = os.path.join(appdata_dir, "config.ini")
    config = configparser.ConfigParser()
    CONFIG["cfg"] = config
    CONFIG["file"] = config_file

    # ===== 游戏列表：内置表 GAMES + 用户点「新增」自己加的（存在 config.ini 的 [Games]）=====
    def load_added_games():
        out = []
        try:
            if config.has_section("Games"):
                for _, v in sorted(config.items("Games")):
                    parts = v.split("|")
                    if len(parts) == 3:
                        out.append((parts[0], parts[1], parts[2]))
        except Exception:
            pass
        return out

    def all_games():
        return list(GAMES) + load_added_games()

    def save_added_game(folder, exe, title):
        try:
            if not config.has_section("Games"):
                config.add_section("Games")
            n = 1
            while config.has_option("Games", "g%d" % n):
                n += 1
            config.set("Games", "g%d" % n, "%s|%s|%s" % (folder, exe, title))
            with open(config_file, "w", encoding='utf-8') as f:
                config.write(f)
            return True
        except Exception:
            return False

    def delete_saved_games(keys):
        """把选中条目从 config.ini 的 [Games] 里去掉，返回 (是否写盘成功, 实际移除了几个)"""
        try:
            added = load_added_games()
            keep = [t for t in added if ("%s|%s|%s" % t) not in keys]
            removed = len(added) - len(keep)
            if config.has_section("Games"):
                config.remove_section("Games")
            if keep:
                config.add_section("Games")
                for i, t in enumerate(keep, 1):
                    config.set("Games", "g%d" % i, "%s|%s|%s" % t)
            with open(config_file, "w", encoding='utf-8') as f:
                config.write(f)
            return True, removed
        except Exception:
            return False, 0

    def open_game_del():
        if not all_games():
            return
        ui["game_checked"] = []
        ui["game_del"] = True
        render()

    def exit_game_del():
        ui["game_del"] = False
        ui["game_checked"] = []
        render()

    def do_delete_games():
        keys = list(ui["game_checked"])
        if not keys:
            messagebox.showinfo("还没勾选", "先在列表里勾选要移除的游戏。")
            return
        names = [k.split("|")[2] for k in keys]
        if not messagebox.askyesno("删除",
                                   "从列表里移除这 %d 个游戏？\n\n%s\n\n"
                                   "只是从列表移除，Games 文件夹里的文件不会被删除。"
                                   % (len(keys), "\n".join(names))):
            return
        ok, removed = delete_saved_games(keys)
        if not ok:
            messagebox.showerror("删除失败", "配置文件写不进去，可能是目录没有写权限。")
            return
        ui["game_del"] = False
        ui["game_checked"] = []
        set_status("已从列表移除 %d 个游戏（文件没动）" % removed)
        render()
        if removed < len(keys):
            messagebox.showinfo(
                "有一个没删掉",
                "还有 %d 个是写死在 GAMES 表里的内置条目，界面上删不掉，\n"
                "要删得改源文件顶部的 GAMES 列表。" % (len(keys) - removed))

    def add_game():
        gdir = os.path.join(EXE_DIR, "Games")
        try:
            os.makedirs(gdir)
        except Exception:
            pass
        path = filedialog.askopenfilename(title="选择游戏程序（.exe）",
                                          initialdir=gdir,
                                          filetypes=[("程序文件", "*.exe"),
                                                     ("所有文件", "*.*")])
        if not path:
            return
        exe = os.path.basename(path)
        folder = os.path.dirname(os.path.abspath(path))
        base = os.path.abspath(gdir)
        inside = False
        try:
            inside = os.path.normcase(os.path.commonpath([folder, base])) == os.path.normcase(base)
        except Exception:
            inside = False
        if not inside:
            messagebox.showwarning("位置不对",
                                   "这个程序不在 Games 文件夹里。\n\n"
                                   "请把整个游戏文件夹放进：\n%s\n\n"
                                   "再点一次「新增游戏」，选里面的 exe。\n\n"
                                   "注意：只搬 exe 不行，游戏还要靠同目录的其它文件才能跑。"
                                   % base)
            return
        rel_folder = "." if os.path.normcase(folder) == os.path.normcase(base) \
            else os.path.relpath(folder, base)
        title = os.path.splitext(exe)[0]
        for f, e, _t in all_games():
            if os.path.normcase(f) == os.path.normcase(rel_folder) and \
               os.path.normcase(e) == os.path.normcase(exe):
                messagebox.showinfo("已经有了", "「%s」已经在列表里了。" % title)
                return
        if not save_added_game(rel_folder, exe, title):
            messagebox.showerror("保存失败", "写不进配置文件，可能是目录没有写权限。")
            return
        set_status("已添加游戏：" + title)
        render()


    is_first_run = True
    if os.path.exists(config_file):
        try:
            config.read(config_file, encoding='utf-8')
            if config.get("Settings", "agreed_disclaimer", fallback="no") == "yes":
                is_first_run = False
            saved_theme = config.get("Settings", "theme", fallback="经典黑绿")
            if saved_theme in THEMES:
                THEME["cur"] = saved_theme
        except Exception:
            pass

    root.title("67工具箱 v" + VERSION)
    root.configure(bg=THEMES[THEME["cur"]]["win"])

    def safe_exit():
        if messagebox.askyesno("安全退出", "确定退出？请确保安装任务已完成！"):
            root.destroy()
    root.protocol("WM_DELETE_WINDOW", safe_exit)

    status_var = tk.StringVar(value="就绪 · 首次启动较慢（5-15 秒）属正常，请耐心等待")
    STATUS["var"] = status_var
    ui = {"page": "电脑工具", "sub": None, "game_del": False, "game_checked": []}
    PAGES = ["电脑工具", "电脑软件", "炫酷特效", "整蛊", "游戏", "网址大全", "设置"]

    def set_theme(name):
        if name not in THEMES:
            return
        THEME["cur"] = name
        try:
            if not config.has_section("Settings"):
                config.add_section("Settings")
            config.set("Settings", "theme", name)
            with open(config_file, "w", encoding='utf-8') as f:
                config.write(f)
        except Exception:
            pass
        build_ui()
        ui["page"] = "设置"
        ui["sub"] = "个性化"
        render()
        flash_tip(root, "已切换到「%s」配色" % name, 3500)

    def build_ui():
        """按当前配色重建整个外壳（换肤时整窗重画，避免残留旧颜色）"""
        for w in root.winfo_children():
            w.destroy()
        th = THEMES[THEME["cur"]]
        root.configure(bg=th["win"])

        nav_frame = tk.Frame(root, bg=th["win"])
        nav_frame.pack(fill="x", padx=16, pady=5)

        status_bar = tk.Label(root, textvariable=status_var, font=("微软雅黑", 9),
                              bg=th["status_bg"], fg=th["status_fg"], anchor="w", padx=10,
                              height=2, justify="left", wraplength=660)
        status_bar.pack(side="bottom", fill="x")

        tk.Button(root, text="安全退出", font=("微软雅黑", 12, "bold"), bg="#8b0000",
                  fg="white", relief="flat", command=safe_exit).pack(side="bottom", pady=12)

        content_frame = tk.Frame(root, bg=th["panel"])
        content_frame.pack(fill="both", expand=True, padx=16, pady=10)
        content_holder, _c_canvas, content_relayout = make_scroll_holder(
            content_frame, th["panel"])
        ui["scroll_relayout"] = content_relayout
        ui["scroll_canvas"] = _c_canvas

        def goto(cat):
            ui["page"] = cat
            ui["sub"] = None
            render()

        # 每个选项 = 按钮 + 下面一条指示条；当前页那条变红，点哪个就跟着移到哪个下面
        ui["nav_cells"] = []
        for cat in PAGES:
            cur = (cat == ui["page"])
            cell = tk.Frame(nav_frame, bg=th["win"])
            cell.pack(side="left", padx=3, expand=True, fill="x")
            btn = tk.Button(cell, text=cat, font=("微软雅黑", 10, "bold"),
                            bg=(th["nav_cur"] if cur else th["nav"]),
                            fg=th["nav_fg"], relief="flat", width=9,
                            cursor="hand2", command=lambda c=cat: goto(c))
            btn.pack(fill="x")
            bar = tk.Frame(cell, height=NAV_BAR_H,
                           bg=(NAV_BAR if cur else th["win"]))
            bar.pack(fill="x")
            ui["nav_cells"].append((cat, btn, bar))

        ui["nav_frame"] = nav_frame
        ui["content"] = content_holder
        render()

    def refresh_nav():
        """只给导航按钮换底色、把红条挪到当前页下面"""
        th = THEMES[THEME["cur"]]
        for cat, btn, bar in ui.get("nav_cells") or []:
            try:
                btn.config(bg=(th["nav_cur"] if cat == ui["page"] else th["nav"]),
                           fg=th["nav_fg"])
                bar.config(bg=(NAV_BAR if cat == ui["page"] else th["win"]))
            except Exception:
                pass

    def clear():
        for w in ui["content"].winfo_children():
            w.destroy()

    def head(title, sub_title=None):
        th = THEMES[THEME["cur"]]
        bar = tk.Frame(ui["content"], bg=th["panel"])
        bar.pack(fill="x", pady=(2, 2))
        tk.Label(bar, text="【%s】" % title, font=("微软雅黑", 16, "bold"),
                 fg=th["accent"], bg=th["panel"]).pack(side="left", padx=8)
        if sub_title:
            tk.Button(bar, text="← 返回设置", font=("微软雅黑", 9), bg=th["btn"],
                      fg=th["btn_fg"], relief="flat",
                      command=lambda: (ui.update(sub=None), render())).pack(side="right", padx=8)
            tk.Label(ui["content"], text=sub_title, font=("微软雅黑", 10),
                     fg=th["dim"], bg=th["panel"]).pack(pady=(0, 6))

    def make_scroll_holder(parent, bg):
        """整页通用的滚动容器：内容超出高度才出竖向滚动条，滚轮仅在指针位于本区域内时生效"""
        canvas = tk.Canvas(parent, bg=bg, highlightthickness=0, bd=0)
        vsb = tk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        holder = tk.Frame(canvas, bg=bg)
        win = canvas.create_window((0, 0), window=holder, anchor="nw")
        state = {"shown": False}

        def relayout(_e=None):
            try:
                w = canvas.winfo_width()
                canvas.itemconfigure(win, width=w)
                canvas.configure(scrollregion=(0, 0, w, holder.winfo_reqheight()))
                need = holder.winfo_reqheight() > (canvas.winfo_height() + 2)
            except Exception:
                return
            if need and not state["shown"]:
                vsb.pack(side="right", fill="y")
                state["shown"] = True
            elif not need and state["shown"]:
                vsb.pack_forget()
                state["shown"] = False
                canvas.yview_moveto(0)

        def wheel(e):
            try:
                if not str(e.widget).startswith(str(canvas)):
                    return          # 滚轮在别的窗口里，不归这里管
                if e.widget.winfo_class() in ("Text", "Scrollbar", "Listbox"):
                    return          # 文本框/滚动条自己管自己的滚轮，别双重滚动
                if holder.winfo_reqheight() <= canvas.winfo_height():
                    return
                canvas.yview_scroll(-2 if getattr(e, "delta", 0) > 0 else 2, "units")
            except Exception:
                pass

        holder.bind("<Configure>", relayout)
        canvas.bind("<Configure>", relayout)
        canvas.bind("<MouseWheel>", wheel)
        canvas.bind_all("<MouseWheel>", wheel)     # 指针在按钮上也照样滚
        canvas.bind("<Button-4>", lambda e: canvas.yview_scroll(-2, "units"))
        canvas.bind("<Button-5>", lambda e: canvas.yview_scroll(2, "units"))
        return holder, canvas, relayout

    def go_site(name, url, desc):
        """点网址：先问去不去，并说明这站干什么；支持「下次不再显示」"""
        if not ask_warn("前往网址",
                        "要打开「%s」吗？\n\n%s\n\n%s" % (name, desc, url),
                        key="url", danger=False, yes="前往",
                        skip_tip="网址大全里所有网站的跳转确认都会被屏蔽。\n\n"
                                 "以后点任何网站都直接打开，不再问你。\n\n"
                                 "想恢复：设置 → 7. 恢复被隐藏的提醒"):
            return
        open_url(url, name)

    def _scroll_by(step):
        cv = ui.get("scroll_canvas")
        if cv is None:
            return
        try:
            if ui["content"].winfo_reqheight() > cv.winfo_height():
                cv.yview_scroll(step * 2, "units")
        except Exception:
            pass

    def content_wheel(e):
        try:
            d = int(getattr(e, "delta", 0))
        except Exception:
            d = 0
        _scroll_by(-1 if d > 0 else 1)
        return "break"

    def bind_wheel_tree(w, handler):
        """页面里每个控件都挂上滚轮：不挂的话滚轮压在按钮上完全没反应"""
        try:
            w.bind("<MouseWheel>", handler, add="+")
            w.bind("<Button-4>", lambda e: (_scroll_by(-1), "break")[1], add="+")
            w.bind("<Button-5>", lambda e: (_scroll_by(1), "break")[1], add="+")
        except Exception:
            pass
        for c in w.winfo_children():
            bind_wheel_tree(c, handler)

    # ===== 关于页：版本号 / 作者连点解锁 =====
    def on_version_click():
        if cfg_get("dev_unlocked", "no") == "yes":
            flash_tip(root, "开发者选项已经在「设置」里了", 3000)
            return
        n = ui.get("v_click", 0) + 1
        ui["v_click"] = n
        if n < DEV_CLICKS:
            flash_tip(root, "版本号 · 还差 %d 次" % (DEV_CLICKS - n), 1500)
            return
        ui["v_click"] = 0
        cfg_set("dev_unlocked", "yes")
        messagebox.showinfo("已解锁",
                            "开发者选项已加入「设置」\n\n设置 → 8. 开发者选项")
        if ui["page"] == "设置" and not ui["sub"]:
            render()

    def on_author_click():
        if cfg_get("hidden_unlocked", "no") == "yes":
            flash_tip(root, "隐藏模式已经在「设置」里了", 3000)
            return
        n = ui.get("a_click", 0) + 1
        ui["a_click"] = n
        if n < AUTHOR_CLICKS:
            flash_tip(root, "作者 · 还差 %d 次" % (AUTHOR_CLICKS - n), 1500)
            return
        ui["a_click"] = 0
        pwd = simpledialog.askstring("口令校验", "输入隐藏模式口令：",
                                     show="*", parent=root)
        if pwd is None:
            return
        if sha256_text(pwd.strip()) != HIDDEN_PWD_SHA:
            messagebox.showerror("口令错误", "口令不对，什么都没解锁。")
            return
        cfg_set("hidden_unlocked", "yes")
        messagebox.showinfo("已解锁", "隐藏模式已加入「设置」\n\n设置 → 9. 隐藏模式")
        if ui["page"] == "设置" and not ui["sub"]:
            render()

    # ===== 开发者选项：源文件 / 调试 / 测试 =====
    def dev_open_source(src):
        if not src:
            messagebox.showwarning("没有源文件",
                                   "程序目录里没找到 .py 文件。\n\n"
                                   "把源文件放到 main.exe 同一层再试。")
            return
        try:
            os.startfile(src)
            set_status("已打开源文件：" + os.path.basename(src))
        except Exception as e:
            messagebox.showerror("打不开",
                                 "%s\n\n手动用记事本打开这个文件：\n%s" % (e, src))

    def dev_open_python(src):
        if not src:
            messagebox.showwarning("没有源文件",
                                   "程序目录里没找到 .py 文件。\n\n"
                                   "把源文件放到 main.exe 同一层再试。")
            return
        py = (shutil.which("pythonw") or shutil.which("python")
              or shutil.which("py"))
        if not py:
            messagebox.showerror("没装 Python",
                                 "这台电脑找不到 Python（或者没进 PATH）。\n\n"
                                 "调试只在你自己装了 Python 的机器上能用，\n"
                                 "分发给同学的包里点了也只能看到这个提示。")
            return
        try:
            subprocess.Popen([py, "-m", "idlelib", src],
                             cwd=os.path.dirname(src) or EXE_DIR)
            set_status("已用 IDLE 打开：" + os.path.basename(src) + "（改完记得保存）")
        except Exception as e:
            messagebox.showerror("打不开 IDLE",
                                 "%s\n\n也可以直接右键源文件用编辑器打开。" % e)

    def dev_restart():
        if not messagebox.askyesno("测试",
                                   "先确认代码在编辑器里已经保存（Ctrl+S）。\n\n"
                                   "工具箱会关掉，然后用新代码重新启动。\n"
                                   "正在跑的安装任务会被中断。\n\n现在重启？"):
            return
        restart_self(root)

    # ===== 隐藏模式：删除 system（全流程整蛊）=====
    def confirm_prank(name, fake_note, think_note):
        """四道确认：先说明是假的 -> 三思而后行 -> 免责声明 -> 手打「我同意」"""
        if not messagebox.askyesno(
                name,
                "先说清楚：这是假的。\n\n" + fake_note + "\n\n要试一下吗？",
                parent=root):
            return False
        if not messagebox.askokcancel(
                "三思而后行",
                think_note + "\n\n没保存的东西现在就去保存。\n\n还要继续吗？",
                icon="warning", parent=root):
            return False
        if not messagebox.askokcancel(
                "免责声明",
                "本特效仅供娱乐，程序不会删除或修改任何文件，\n"
                "也不会真的终止任何进程，屏幕上滚出来的进程名和 PID 只是显示。\n\n"
                "全屏窗口会盖住其他程序，请确认手上的东西已经保存。\n"
                "由此产生的一切后果由使用者自行承担。\n\n同意并继续？",
                parent=root):
            return False
        t = simpledialog.askstring("最后确认",
                                   "请输入「我同意」三个字，才会真正开始：",
                                   parent=root)
        if t is None or t.strip() != "我同意":
            messagebox.showinfo("已取消", "输入不对，什么都没启动。")
            return False
        return True

    def fake_delete_flow():
        if not confirm_prank(
                "删除 system",
                "不会删任何系统文件，也不会真的搞坏电脑，就是一整套整蛊特效。",
                "接下来屏幕会变得很吓人：\n\n"
                "· 桌面到处弹图片，一张停 5 秒\n"
                "· 放几段音乐\n"
                "· 白底方框铺满整屏\n"
                "· 四个黑窗口同时扫盘\n"
                "· 假的格式化界面跑完以后，真的会重启电脑"):
            return
        run_fake_delete()

    def fake_upgrade_flow():
        if not confirm_prank(
                "系统升级",
                "不会真的装任何东西，也不会真的关机或重启，\n"
                "整个过程就是一串画出来的画面，按 ESC 就回来了。",
                "接下来会依次发生：\n\n"
                "· 弹出一个 Windows 3.1 安装程序，一路点「下一步」\n"
                "· 假关机、黑屏、假开机自检\n"
                "· Microsoft 大字开屏，然后直接转蓝屏\n"
                "· 蓝屏上不断涌出乱码，机器开始滴滴叫\n\n"
                "全程按 ESC 或回车随时退出"):
            return
        fake_upgrade_screen(root)

    def fake_root_flow():
        if not confirm_prank(
                "一键 root",
                "不会真的 root 任何设备，也不会改系统里一个文件、动一个权限。\n"
                "就是一屏照着手机骗子 App 画的界面，看着像在提权，其实什么都没做。",
                "接下来会依次发生：\n\n"
                "· 弹出一个「一键 root 大师」的窗口，点「开始 ROOT」\n"
                "· 转 5 秒钟，然后直接告诉你 ROOT 失败\n"
                "· 接着来一段全屏的假删除系统界面，一路删下去\n"
                "· 删完界面清空，只剩两块字满屏乱撞，碰边反弹\n"
                "· 按 ESC 或回车，出密码框，密码是作者名\n\n"
                "全程按 ESC 或回车都能退，一个文件都不会删"):
            return
        fake_root_screen(root)

    def fake_bsod_flow():
        if not confirm_prank(
                "系统蓝屏",
                "不会真的蓝屏，也不会真的去结束任何进程，\n"
                "屏幕上就是一张假的蓝屏画面，看完按 ESC 就回来了。",
                "接下来整个屏幕会变成蓝底白字：\n\n"
                "· Win7 那张 CRITICAL_PROCESS_DIED 的提示原样铺上去\n"
                "· 点阵字，扁而糙，没有抗锯齿，跟老机器一个味道\n\n"
                "按 ESC 或回车随时退出，不会重启"):
            return
        fake_bsod_screen(root)

    def run_fake_delete():
        set_status("删除 system · 整蛊进行中（假的，一个文件都不会删）")
        pics = collect_pictures(10)
        audios = collect_audio(3)

        def after_cmds():
            def on_finish():
                reboot_countdown(root)
            fake_delete_screen(root, on_finish)

        def after_boxes():
            spawn_scanners(root, after_cmds)

        def after_audio():
            show_box_wall(root, after_boxes)

        def after_pics():
            play_audio_series(root, audios, after_audio)

        # 一张图停 5 秒，间隔 1 秒弹下一张
        idx = {"n": 0}

        def one_pic():
            if idx["n"] >= len(pics):
                root.after(500, after_pics)
                return
            p = pics[idx["n"]]
            idx["n"] += 1
            win = pop_picture(root, p)

            def close_it():
                try:
                    win.destroy()
                except Exception:
                    pass
                root.after(1000, one_pic)

            root.after(5000, close_it)

        root.after(400, one_pic)

    def render():
        th = THEMES[THEME["cur"]]
        clear()
        refresh_nav()
        page, sub = ui["page"], ui["sub"]

        btn_s = {"font": ("微软雅黑", 11), "bg": th["btn"], "fg": th["btn_fg"],
                 "activebackground": th["accent"], "activeforeground": th["win"],
                 "relief": "flat", "width": 20, "height": 2}
        btn_s2 = dict(btn_s, width=15)
        btn_g = {"font": ("微软雅黑", 10), "bg": th["btn"], "fg": th["btn_fg"],
                 "activebackground": th["accent"], "activeforeground": th["win"],
                 "relief": "flat", "width": 17, "height": 2}

        if page == "设置" and sub:
            head("设置", {"关于": "版本与作者", "用户协议": "使用前请务必读完",
                          "个性化": "换一套界面配色",
                          "开发者选项": "源文件 · 调试 · 测试",
                          "隐藏模式": "全是假的，别当真"}.get(sub, ""))
            if sub == "关于":
                tk.Label(ui["content"], text="67工具箱", font=("微软雅黑", 18, "bold"),
                         fg=th["accent"], bg=th["panel"]).pack(pady=(30, 4))
                tk.Button(ui["content"], text="版本号：V%s" % VERSION,
                          font=("微软雅黑", 13), bg=th["panel"], fg=th["text"],
                          activebackground=th["btn"], activeforeground=th["text"],
                          relief="flat", bd=0, cursor="hand2",
                          command=on_version_click).pack(pady=4)
                tk.Button(ui["content"], text="作者：cgj9",
                          font=("微软雅黑", 13), bg=th["panel"], fg=th["text"],
                          activebackground=th["btn"], activeforeground=th["text"],
                          relief="flat", bd=0, cursor="hand2",
                          command=on_author_click).pack(pady=4)
                tk.Label(ui["content"], text="GitHub 主页：github.com/cgj9",
                         font=("微软雅黑", 10), fg=th["dim"], bg=th["panel"]).pack(pady=(14, 4))
                tk.Button(ui["content"], text="前往 GitHub 项目主页 →",
                          font=("微软雅黑", 11, "bold"), bg=th["nav_cur"],
                          fg=th["nav_fg"], activebackground=th["nav_cur"],
                          activeforeground=th["nav_fg"], relief="flat", cursor="hand2",
                          padx=20, pady=6, command=open_github).pack(pady=8)
                tk.Label(ui["content"], text="会用系统默认浏览器打开，仓库都在主页上，往下翻就能看到",
                         font=("微软雅黑", 9), fg=th["dim"], bg=th["panel"]).pack()
                return
            if sub == "用户协议":
                t = scrolledtext.ScrolledText(ui["content"], bg=th["status_bg"],
                                              fg=th["text"], font=("微软雅黑", 9),
                                              wrap="word", relief="flat", padx=8, pady=6)
                t.pack(fill="both", expand=True, padx=6, pady=(0, 6))
                t.insert("1.0", EULA_ZH)
                t.config(state="disabled")
                return
            if sub == "个性化":
                tk.Label(ui["content"], text="三种预设，点一下立刻生效，并记到配置文件里",
                         font=("微软雅黑", 9), fg=th["dim"], bg=th["panel"]).pack(pady=(0, 10))
                box = tk.Frame(ui["content"], bg=th["panel"])
                box.pack(pady=6)
                for i, (name, col) in enumerate(THEMES.items()):
                    card = tk.Frame(box, bg=col["panel"], highlightthickness=2,
                                    highlightbackground=(th["accent"] if name == THEME["cur"] else col["nav"]))
                    card.grid(row=0, column=i, padx=10)
                    tk.Label(card, text=name, font=("微软雅黑", 11, "bold"),
                             bg=col["panel"], fg=col["accent"], width=12).pack(padx=6, pady=(10, 4))
                    tk.Label(card, text="背景 / 文字", font=("微软雅黑", 8),
                             bg=col["panel"], fg=col["dim"]).pack()
                    tk.Label(card, text="■ ■ ■", font=("微软雅黑", 12, "bold"),
                             bg=col["panel"], fg=col["btn"]).pack(pady=(2, 4))
                    tk.Button(card, text=("使用中" if name == THEME["cur"] else "使用"),
                              font=("微软雅黑", 9), bg=col["btn"], fg=col["btn_fg"],
                              relief="flat", width=10,
                              command=lambda n=name: set_theme(n)).pack(pady=(0, 10))
                tk.Label(ui["content"], text="换肤会重画整个窗口，正在进行的任务不受影响",
                         font=("微软雅黑", 8), fg=th["dim"], bg=th["panel"]).pack(pady=(14, 0))
                return

            if sub == "开发者选项":
                src = pick_source_file()
                tk.Label(ui["content"],
                         text="作者自用入口 · 分发给别人的包里，调试会提示没装 Python",
                         font=("微软雅黑", 9), fg=th["dim"], bg=th["panel"]).pack(pady=(0, 12))
                tk.Label(ui["content"],
                         text="当前源文件：%s" % (src or "没找到（.py 要和 main.exe 放在同一层）"),
                         font=("微软雅黑", 10), fg=th["text"], bg=th["panel"],
                         wraplength=620, justify="left").pack(pady=(0, 14))
                dbox = tk.Frame(ui["content"], bg=th["panel"])
                dbox.pack()
                dbtns = [("1. 打开源文件", lambda: dev_open_source(src)),
                         ("2. 用 Python 调试", lambda: dev_open_python(src)),
                         ("3. 测试（保存并重启）", lambda: dev_restart())]
                for i, (label, cmd) in enumerate(dbtns):
                    tk.Button(dbox, text=label, command=cmd, **btn_g).grid(
                        row=i // 2, column=i % 2, padx=6, pady=6)
                tk.Label(ui["content"],
                         text="打开源文件 = 用系统默认程序打开这个 .py\n"
                              "用 Python 调试 = 用 IDLE 打开同一个文件，改完按 Ctrl+S 保存\n"
                              "测试 = 关掉当前窗口，用改好的代码重新启动",
                         font=("微软雅黑", 9), fg=th["dim"], bg=th["panel"],
                         justify="left", wraplength=620).pack(pady=(18, 0))
                return
            if sub == "隐藏模式":
                tk.Label(ui["content"], text="这四项全是假的，只出效果，不动系统",
                         font=("微软雅黑", 10, "bold"), fg="#ff4444",
                         bg=th["panel"]).pack(pady=(0, 12))
                hbox = tk.Frame(ui["content"], bg=th["panel"])
                hbox.pack()
                hbtns = [("1. 删除 system", fake_delete_flow),
                         ("2. 蓝屏", fake_bsod_flow),
                         ("3. 系统升级", fake_upgrade_flow),
                         ("4. 一键 root", fake_root_flow)]
                for i, (label, cmd) in enumerate(hbtns):
                    tk.Button(hbox, text=label, command=cmd, **btn_g).grid(
                        row=i // 2, column=i % 2, padx=6, pady=6)
                tk.Label(ui["content"],
                         text="第 1 项要过四道确认，最后手打「我同意」才启动；\n"
                              "假删除界面按 ESC 或回车能提前关，真重启前还有 5 秒可以取消。",
                         font=("微软雅黑", 9), fg=th["dim"], bg=th["panel"],
                         justify="left", wraplength=620).pack(pady=(18, 0))
                return

        if page == "电脑工具":
            head("电脑工具")
            tk.Label(ui["content"], text="注意！补丁与运行库仅限 Win7",
                     font=("微软雅黑", 10, "bold"), fg="#ff4444",
                     bg=th["panel"]).pack(pady=2)
            tk.Label(ui["content"], text="首次启动较慢请耐心等待；安装类操作会自己弹窗，走完再关",
                     font=("微软雅黑", 9), fg=th["dim"], bg=th["panel"]).pack(pady=(0, 6))
            packs = [("3. Win7 补丁包", "patch.exe", "Win7 补丁包 (UpdatePack7R2)",
                      "补丁合集，约 800MB。\n安装过程 10~30 分钟，会多次重启。\n请勿在安装中关闭电脑。"),
                     ("4. 运行库合集", "runtime.exe", "微软常用运行库合集",
                      "含 VC++ 2005-2022 与 UCRT，32/64 位齐全。\n安装时注意取消推广勾选。"),
                     ("5. 游戏恢复包", "restore.exe", "游戏恢复包",
                      "修复被安全软件删除的游戏组件。"),
                     ("6. .NET Framework 4.8", "dotnet48.exe", ".NET Framework 4.8",
                      "部分启动器与游戏组件需要，不玩可跳过。\n安装耗时 3~10 分钟，装完必须重启。"),
                     ("7. DirectX 9.0c", "dx9.exe", "DirectX 9.0c",
                      "植物大战僵尸 必需。\n这是自解压包：先选目录解压，\n再进入该目录运行 DXSETUP.exe。")]
            items = [("1. 内存清理", clean_memory),
                     ("2. 垃圾清理", lambda: clean_temp(root))]
            for label, exe, title, hint in packs:
                items.append((label, lambda e=exe, t=title, h=hint: run_pack(e, t, h)))
            grid = tk.Frame(ui["content"], bg=th["panel"])
            grid.pack(pady=4)
            for i, (label, cmd) in enumerate(items):
                tk.Button(grid, text=label, command=cmd, **btn_g).grid(
                    row=i // 2, column=i % 2, padx=6, pady=5)

        elif page == "电脑软件":
            head("电脑软件")
            tools = [("命令提示符", "cmd"), ("终端", "powershell"), ("屏幕键盘", "osk"),
                     ("远程桌面", "mstsc"), ("系统属性", "sysdm.cpl"), ("控制面板", "control.exe"),
                     ("事件查看器", "eventvwr.msc"), ("电脑配置", "dxdiag"), ("注册表", "regedit")]
            f = tk.Frame(ui["content"], bg=th["panel"])
            f.pack(pady=5)
            for idx, (t, c) in enumerate(tools):
                tk.Button(f, text=t, font=("微软雅黑", 11), bg=th["btn"], fg=th["btn_fg"],
                          relief="flat", width=18,
                          command=lambda cmd=c, title=t: open_tool(cmd, title)).grid(
                    row=idx // 2, column=idx % 2, padx=5, pady=5)

        elif page == "炫酷特效":
            head("炫酷特效")
            effects = [("1. 数字雨", effect_matrix_rain),
                       ("2. 经典扫盘", effect_disk_scan),
                       ("3. 3D 字符地球", effect_3d_earth),
                       ("4. 星空穿越", effect_starfield),
                       ("5. 等离子云", effect_plasma),
                       ("6. 万花筒", effect_kaleidoscope),
                       ("7. 旋转立方体", effect_cube),
                       ("8. 文字粒子", effect_particle_text),
                       ("9. 时间隧道", effect_tunnel),
                       ("10. 静电雪花", effect_static_snow),
                       ("11. 生命游戏", effect_life)]
            fg = tk.Frame(ui["content"], bg=th["panel"])
            fg.pack(pady=6)
            for i, (t, cmd) in enumerate(effects):
                tk.Button(fg, text=t, command=cmd, **btn_s2).grid(
                    row=i // 2, column=i % 2, padx=6, pady=6)

        elif page == "整蛊":
            head("整蛊")
            tk.Label(ui["content"],
                     text="下面每一项都只是屏幕上的假象，开之前会先给你看一段长说明，"
                          "这段说明不会被「下次不再显示」静音",
                     font=("微软雅黑", 9), fg=th["dim"], bg=th["panel"],
                     wraplength=660, justify="left").pack(pady=(0, 8))
            pranks = [("1. 磁盘分裂", prank_disk_split),
                      ("2. 屏幕乱闪", lambda: prank_screen_flash(root)),
                      ("3. 用户分裂", prank_user_split),
                      ("4. 假的 Windows 更新", prank_win_update),
                      ("5. 假磁盘检查", prank_chkdsk),
                      ("6. 假杀毒扫描", prank_antivirus),
                      ("7. 假锁屏", prank_lock_screen),
                      ("8. 屏幕碎裂", prank_screen_crack),
                      ("9. 假回收站清空", prank_recycle),
                      ("10. 假内存不足", prank_lowmem)]
            pg = tk.Frame(ui["content"], bg=th["panel"])
            pg.pack(pady=6)
            for i, (t, cmd) in enumerate(pranks):
                tk.Button(pg, text=t, command=cmd, **btn_s2).grid(
                    row=i // 2, column=i % 2, padx=6, pady=6)

        elif page == "游戏":
            head("游戏")
            games = all_games()
            if not games:
                ui["game_del"] = False
                ui["game_checked"] = []
                row = tk.Frame(ui["content"], bg=th["panel"])
                row.pack(pady=(46, 2))
                tk.Label(row, text="这里没有游戏", font=("微软雅黑", 11),
                         fg=th["dim"], bg=th["panel"]).pack(side="left")
                q = tk.Label(row, text="?", font=("微软雅黑", 12, "bold"),
                             fg="#2196f3", bg=th["panel"], cursor="hand2")
                q.pack(side="left", padx=(5, 0))
                q.bind("<Button-1>", lambda e: messagebox.showinfo(
                    "怎么加游戏",
                    "1. 把游戏的整个文件夹放进 Games 目录\n"
                    "   路径：%s\n\n"
                    "2. 回到这里点「新增游戏」，选中里面的 exe\n\n"
                    "3. 文件名保持原样，不要变成 xxx.exe.exe\n\n"
                    "加进来的游戏会被记住，下次打开还在。"
                    % os.path.join(EXE_DIR, "Games")))
                tk.Button(ui["content"], text="+ 新增游戏", command=add_game,
                          **btn_g).pack(pady=(20, 6))
            else:
                holder = tk.Frame(ui["content"], bg=th["panel"])
                holder.pack(fill="both", expand=True)
                holder.grid_columnconfigure(0, weight=1)
                holder.grid_columnconfigure(1, weight=1)
                if ui["game_del"]:
                    tip = ("勾选要移除的游戏，然后点「删除选中」\n"
                           "只是从列表里去掉，Games 文件夹里的文件不会被删")
                else:
                    tip = "游戏首次加载需要 1-3 分钟，请耐心等待，不要重复点击"
                tk.Label(holder, text=tip, font=("微软雅黑", 9), fg="#ffaa00",
                         bg=th["panel"], justify="center").grid(
                    row=0, column=0, columnspan=2, pady=(0, 8))
                for i, (folder, exe, title) in enumerate(games):
                    r_idx, c_idx = 1 + i // 2, i % 2
                    if ui["game_del"]:
                        key = "%s|%s|%s" % (folder, exe, title)
                        var = tk.BooleanVar(value=(key in ui["game_checked"]))

                        def _toggle(k=key, v=var):
                            if v.get():
                                if k not in ui["game_checked"]:
                                    ui["game_checked"].append(k)
                            else:
                                if k in ui["game_checked"]:
                                    ui["game_checked"].remove(k)

                        tk.Checkbutton(holder, text=title, variable=var, command=_toggle,
                                       font=("微软雅黑", 10), fg=th["text"], bg=th["panel"],
                                       selectcolor=th["btn"], activebackground=th["panel"],
                                       activeforeground=th["accent"], anchor="w", width=15,
                                       relief="flat", highlightthickness=0).grid(
                            row=r_idx, column=c_idx, sticky="w", padx=8, pady=4)
                    else:
                        tk.Button(holder, text=title,
                                  command=lambda f=folder, e=exe, t=title: run_game(f, e, t),
                                  **btn_s2).grid(row=r_idx, column=c_idx, padx=6, pady=5)
                act = tk.Frame(holder, bg=th["panel"])
                act.grid(row=1 + (len(games) + 1) // 2, column=0, columnspan=2, pady=(14, 8))
                if ui["game_del"]:
                    tk.Button(act, text="删除选中", command=do_delete_games,
                              **btn_g).pack(side="left", padx=6)
                    tk.Button(act, text="取消", command=exit_game_del,
                              **btn_g).pack(side="left", padx=6)
                else:
                    tk.Button(act, text="+ 新增游戏", command=add_game,
                              **btn_g).pack(side="left", padx=6)
                    tk.Button(act, text="删除", command=open_game_del,
                              **btn_g).pack(side="left", padx=6)

        elif page == "网址大全":
            head("网址大全")
            tk.Label(ui["content"],
                     text="点一下会先问你要不要去，并说明这站是干什么的",
                     font=("微软雅黑", 9), fg=th["dim"],
                     bg=th["panel"]).pack(pady=(0, 8))
            holder = tk.Frame(ui["content"], bg=th["panel"])
            holder.pack(fill="both", expand=True)
            holder.grid_columnconfigure(0, weight=1)
            holder.grid_columnconfigure(1, weight=1)
            for i, (name, url, desc) in enumerate(SITES):
                tk.Button(holder, text=name,
                          command=lambda n=name, u=url, d=desc: go_site(n, u, d),
                          **btn_s2).grid(row=i // 2, column=i % 2, padx=6, pady=5)

        elif page == "设置":
            head("设置")
            tk.Label(ui["content"], text="点下面任意一项进入",
                     font=("微软雅黑", 9), fg=th["dim"], bg=th["panel"]).pack(pady=(0, 12))
            warn_label = "7. 恢复被隐藏的提醒"
            _hidden = warn_hidden_list()
            if _hidden:
                warn_label += "（%d 条已静音）" % len(_hidden)
            entries = [("1. 制作者人员清单", show_credits),
                       ("2. 个性化", lambda: (ui.update(sub="个性化"), render())),
                       ("3. 恢复分裂用户", self_restore_users),
                       ("4. 清理虚假磁盘", self_clean_fake_drives),
                       ("5. 用户协议", lambda: (ui.update(sub="用户协议"), render())),
                       ("6. 关于", lambda: (ui.update(sub="关于"), render())),
                       (warn_label, restore_warns)]
            if cfg_get("dev_unlocked", "no") == "yes":
                entries.append(("8. 开发者选项",
                                lambda: (ui.update(sub="开发者选项"), render())))
            if cfg_get("hidden_unlocked", "no") == "yes":
                entries.append(("9. 隐藏模式",
                                lambda: (ui.update(sub="隐藏模式"), render())))
            grid = tk.Frame(ui["content"], bg=th["panel"])
            grid.pack(pady=4)
            for i, (label, cmd) in enumerate(entries):
                tk.Button(grid, text=label, command=cmd, **btn_g).grid(
                    row=i // 2, column=i % 2, padx=6, pady=6)

        # 这一页画完了：滚轮挂到每个控件上，再重算滚动范围和滚动条
        bind_wheel_tree(ui["content"], content_wheel)
        try:
            ui["scroll_relayout"]()
        except Exception:
            pass

    def version_screen(on_ok, scanning=True):
        """进主界面前拦一道：不是 Win7 就不放行
        scanning=True 先显示“正在检测”，False 直接给结论"""
        th = THEMES[THEME["cur"]]
        root.deiconify()
        root.configure(bg=th["win"])

        def clear():
            for w in root.winfo_children():
                w.destroy()

        def show_mismatch(ver_text):
            clear()
            box = tk.Frame(root, bg=th["win"])
            box.place(relx=0.5, rely=0.42, anchor="center")
            tk.Label(box, text="版本不匹配", font=("微软雅黑", 18, "bold"),
                     fg="#e53935", bg=th["win"]).pack(pady=(0, 10))
            tk.Label(box,
                     text="67工具箱只适配 Windows 7（各版本、SP1、32/64 位都算）\n\n"
                          "检测到：%s\n\n"
                          "系统不对的话，补丁、运行库、系统工具这些功能会失效，\n"
                          "所以默认不放你进去。" % ver_text,
                     font=("微软雅黑", 10), fg=th["dim"], bg=th["win"],
                     justify="center").pack(pady=(0, 16))
            row = tk.Frame(box, bg=th["win"])
            row.pack()
            tk.Button(row, text="退出", font=("微软雅黑", 10),
                      bg=th["btn"], fg=th["btn_fg"], activebackground=th["accent"],
                      activeforeground=th["win"], relief="flat", width=8, height=2,
                      command=lambda: root.destroy()).pack(side="left", padx=8)
            tk.Button(row, text="前往作者 GitHub 主页下载适配版本", font=("微软雅黑", 10),
                      bg=th["btn"], fg=th["btn_fg"], activebackground=th["accent"],
                      activeforeground=th["win"], relief="flat", width=30, height=2,
                      command=lambda: open_url(GITHUB_URL, "打开 GitHub")
                      ).pack(side="left", padx=8)

            # 测试用口令：输对直接绕过系统检测
            pass_box = tk.Frame(box, bg=th["win"])
            pass_box.pack(pady=(18, 0))
            tk.Label(pass_box, text="测试口令（输对可绕过检测）：", font=("微软雅黑", 9),
                     fg=th["dim"], bg=th["win"]).pack(side="left", padx=(0, 6))
            pwd_ent = tk.Entry(pass_box, show="*", width=18, font=("微软雅黑", 10),
                               bg=th["panel"], fg=th["text"],
                               insertbackground=th["text"], relief="flat")
            pwd_ent.pack(side="left", padx=(0, 6))
            pwd_ent.focus_set()

            def try_pass(_e=None):
                if sha256_text(pwd_ent.get().strip()) == HIDDEN_PWD_SHA:
                    set_status("已用测试口令绕过系统检测")
                    on_ok()
                else:
                    pwd_ent.delete(0, "end")
                    set_status("测试口令不对")

            tk.Button(pass_box, text="绕过", font=("微软雅黑", 9),
                      bg=th["btn"], fg=th["btn_fg"], activebackground=th["accent"],
                      activeforeground=th["win"], relief="flat", width=6,
                      command=try_pass).pack(side="left")
            pwd_ent.bind("<Return>", try_pass)

        def check():
            is_win7, ver_text = detect_windows_version()
            if is_win7:
                on_ok()
            else:
                show_mismatch(ver_text)

        if not scanning:
            check()
            return
        box = tk.Frame(root, bg=th["win"])
        box.place(relx=0.5, rely=0.42, anchor="center")
        tk.Label(box, text="正在检测系统版本，请稍后……", font=("微软雅黑", 13, "bold"),
                 fg=th["accent"], bg=th["win"]).pack(pady=(0, 8))
        tk.Label(box, text="先确认这台电脑能不能正常运行 67工具箱", font=("微软雅黑", 9),
                 fg=th["dim"], bg=th["win"]).pack()
        root.after(1400, check)

    def enter():
        root.deiconify()
        ui["page"] = "电脑工具"
        ui["sub"] = None
        build_ui()
        root.after(1200, lambda: flash_tip(
            root,
            "使用提示\n\n"
            "- 首次启动较慢（5-15 秒），已加载完就不用再等\n"
            "- 游戏首次加载 1-3 分钟，别重复点击\n"
            "- 安装补丁/运行库时，弹窗走完再关\n"
            "- 按钮点完看底部状态栏，会告诉你结果",
            9000))

    if is_first_run:
        def on_agree():
            try:
                if not config.has_section("Settings"):
                    config.add_section("Settings")
                config.set("Settings", "agreed_disclaimer", "yes")
                config.set("Settings", "theme", THEME["cur"])
                with open(config_file, "w", encoding='utf-8') as f:
                    config.write(f)
            except Exception:
                pass
            version_screen(enter)

        root.withdraw()
        state = show_agreement(root, on_agree)
        if not state["ok"]:
            return
    else:
        version_screen(enter, scanning=False)

    root.mainloop()


if __name__ == "__main__":
    if not single_instance():
        if not _focus_existing_window():
            try:
                messagebox.showwarning(
                    "已经在运行",
                    "67工具箱已经开着一个了。\n\n"
                    "去任务栏把那个窗口点出来就行。\n"
                    "任务栏里也没有的话，多半是上一个卡在后台了，\n"
                    "打开任务管理器结束 67工具箱，再重新打开。")
            except Exception:
                pass
        sys.exit(0)
    sys.excepthook = lambda t, e, tb: log_crash("未捕获", t, e, tb)
    try:
        create_gui()
    except SystemExit:
        raise
    except BaseException:
        log_crash("启动", *sys.exc_info())
        _tip("启动失败",
             "67工具箱启动时出错了，没进到主界面。\n\n"
             "错误已经记到：\n%s\n\n"
             "把最后几行发给我就能定位。" % LOG_PATH)
        raise
#（注：内容由AI生成）
