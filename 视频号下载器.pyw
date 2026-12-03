# -*- coding: utf-8 -*-
"""视频号下载器：粘贴分享链接 → 下载，双击即用。"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

WX_EXE_CANDIDATES = [
    os.path.expanduser(r"~\.local\bin\wx-downloader.exe"),
    os.path.expanduser(r"~\AppData\Roaming\uv\tools\wx-downloader\Scripts\wx-downloader.exe"),
]
URL_RE = re.compile(r"https?://\S+")
SPH_RE = re.compile(r"(https?://(?:weixin\.qq\.com/sph/|channels\.weixin\.qq\.com/(?:finder-preview|web)/)[^\s\"'<>]+)")
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm")
RECEIPT_RE = re.compile(r"^\.wx-[0-9a-f]{12}\.json$", re.I)
RECORD_NAME = "已下载链接.txt"


def link_key(url):
    """同一条视频的分享链接可能有不同尾巴，统一按视频 ID 去重。"""
    m = re.search(r"/sph/([A-Za-z0-9]+)", url)
    if m:
        return "sph:" + m.group(1)
    m = re.search(r"[?&]id=([A-Za-z0-9]+)", url)
    if m:
        return "id:" + m.group(1)
    return url.strip()


def find_exe():
    """优先 PATH，其次常见 uv 安装位置，最后留命令名让系统自己找。"""
    p = shutil.which("wx-downloader")
    if p:
        return p
    for c in WX_EXE_CANDIDATES:
        if os.path.isfile(c):
            return c
    return "wx-downloader"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("视频号下载器")
        self.geometry("560x430")
        self.minsize(520, 380)
        self.exe = find_exe()
        self.running = False
        self.logging_in = False
        self.download_dir = self._current_dir()
        self._build()
        # 打包成 exe 后 __file__ 在临时目录，要用 exe 自身所在目录存记录
        base = os.path.dirname(os.path.abspath(sys.argv[0])) if getattr(sys, "frozen", False) \
            else os.path.dirname(os.path.abspath(__file__))
        self.record_file = os.path.join(base, RECORD_NAME)
        self._downloaded, self._saved_urls = self._load_records()
        self._seen_clip = set()   # 本次会话剪贴板已识别过的链接，仅防重复填入
        self._log(f"就绪。下载保存到：{self.download_dir}（已记录 {len(self._downloaded)} 条已下载链接）")
        self._last_clip = ""
        self.after(600, self._poll_clipboard)

    # ---------- 已下载记录（防重复） ----------
    def _load_records(self):
        keys, urls = set(), []
        try:
            with open(self.record_file, encoding="utf-8") as f:
                for line in f:
                    u = line.strip()
                    if u and u not in urls:
                        urls.append(u)
                        keys.add(link_key(u))
        except OSError:
            pass
        # 兜底：下载目录里现存的 .wx-*.json 记录也算已下载
        try:
            for fn in os.listdir(self.download_dir):
                if RECEIPT_RE.match(fn):
                    with open(os.path.join(self.download_dir, fn), encoding="utf-8") as f:
                        src = json.load(f).get("source_url", "")
                    if src:
                        keys.add(link_key(src))
        except (OSError, ValueError, AttributeError):
            pass
        return keys, urls

    def _save_records(self, url):
        if link_key(url) in self._downloaded:
            return
        self._downloaded.add(link_key(url))
        self._saved_urls.append(url)
        try:
            with open(self.record_file, "w", encoding="utf-8") as f:
                f.write("\n".join(self._saved_urls) + "\n")
        except OSError as e:
            self._log(f"⚠ 下载记录写入失败：{e}")

    # ---------- 剪贴板监视 ----------
    def _poll_clipboard(self):
        try:
            clip = self.clipboard_get()
        except Exception:
            clip = ""
        if clip and clip != self._last_clip:
            self._last_clip = clip
            new = [u for u in SPH_RE.findall(clip)
                   if link_key(u) not in self._downloaded and link_key(u) not in self._seen_clip]
            if new:
                for u in new:
                    self._seen_clip.add(link_key(u))
                existing = self.txt.get("1.0", "end").strip()
                self.txt.insert("end", ("" if existing.endswith("\n") or not existing else "\n") + "\n".join(new) + "\n")
                self._log(f"已自动识别 {len(new)} 个链接。")
                if self.auto_var.get():
                    self.after(200, self.on_download)
        self.after(800, self._poll_clipboard)

    # ---------- 配置 ----------
    def _current_dir(self):
        try:
            p = subprocess.run([self.exe, "config", "show"], capture_output=True,
                               text=True, encoding="utf-8", errors="replace",
                               creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
            return json.loads(p.stdout).get("download_dir", os.path.expanduser(r"~\Downloads\wx-channels"))
        except Exception:
            return os.path.expanduser(r"~\Downloads\wx-channels")

    # ---------- 界面 ----------
    def _build(self):
        top = ttk.Frame(self, padding=8)
        top.pack(fill="both", expand=True)

        ttk.Label(top, text="粘贴视频号分享链接（一行一个，直接粘贴微信复制的整段文字也行）：").pack(anchor="w")
        self.txt = tk.Text(top, height=7, font=("Microsoft YaHei", 10), undo=True)
        self.txt.pack(fill="both", expand=True, pady=(4, 8))

        bar = ttk.Frame(top)
        bar.pack(fill="x")

        self.btn_dl = ttk.Button(bar, text="下载", command=self.on_download)
        self.btn_dl.pack(side="left")

        self.btn_clear = ttk.Button(bar, text="清空", command=lambda: self.txt.delete("1.0", "end"))
        self.btn_clear.pack(side="left", padx=(6, 0))

        self.btn_rename = ttk.Button(bar, text="手动重命名…", command=self.on_rename)
        self.btn_rename.pack(side="left", padx=(18, 0))

        self.btn_dir = ttk.Button(bar, text="设置下载目录…", command=self.on_set_dir)
        self.btn_dir.pack(side="left", padx=(6, 0))

        self.btn_open = ttk.Button(bar, text="打开下载文件夹", command=self.on_open_dir)
        self.btn_open.pack(side="left", padx=(6, 0))

        self.btn_login = ttk.Button(bar, text="重新扫码登录", command=self.on_login)
        self.btn_login.pack(side="right")

        self.auto_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="识别到链接自动下载", variable=self.auto_var).pack(side="right", padx=(0, 10))

        self.progress = ttk.Label(top, text="", foreground="#666666")
        self.progress.pack(anchor="w", pady=(6, 0))

        logf = ttk.LabelFrame(top, text="日志", padding=4)
        logf.pack(fill="both", expand=True, pady=(6, 0))
        self.log = tk.Text(logf, height=8, font=("Microsoft YaHei", 9),
                           state="disabled", background="#fafafa", relief="flat")
        self.log.pack(fill="both", expand=True)

    def _log(self, msg):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # ---------- 动作 ----------
    def on_set_dir(self):
        d = filedialog.askdirectory(initialdir=self.download_dir, title="选择下载保存目录")
        if not d:
            return
        p = subprocess.run([self.exe, "config", "set", "download_dir", d], capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
        if p.returncode == 0:
            self.download_dir = d
            self._log(f"下载目录已改为：{d}")
        else:
            messagebox.showerror("失败", "设置失败：" + (p.stderr or p.stdout or "").strip()[:200])

    def on_open_dir(self):
        os.makedirs(self.download_dir, exist_ok=True)
        os.startfile(self.download_dir)

    def on_rename(self):
        # 只针对刚下载的那个视频，不用手动挑
        target = getattr(self, "last_file", None)
        if not target or not os.path.isfile(os.path.join(self.download_dir, target)):
            # 本次没下载过就取目录里最新的视频
            try:
                cands = [(os.path.getmtime(os.path.join(self.download_dir, f)), f)
                         for f in os.listdir(self.download_dir)
                         if os.path.isfile(os.path.join(self.download_dir, f))
                         and f.lower().endswith((".mp4", ".mov", ".mkv", ".webm"))]
            except OSError:
                cands = []
            if not cands:
                messagebox.showinfo("提示", "下载目录里没有视频。先下载一个再改名。")
                return
            target = max(cands)[1]

        dlg = tk.Toplevel(self)
        dlg.title("手动重命名")
        dlg.geometry("460x150")
        dlg.resizable(False, False)
        dlg.transient(self)
        dlg.grab_set()

        ttk.Label(dlg, text=f"刚下载的视频：{target}", padding=(10, 10)).pack(anchor="w")
        ttk.Label(dlg, text="改成（不用写 .mp4）：", padding=(10, 2)).pack(anchor="w")
        var_name = tk.StringVar()
        ent = ttk.Entry(dlg, textvariable=var_name, font=("Microsoft YaHei", 10))
        ent.pack(fill="x", padx=10)
        ent.focus_set()

        def do_rename():
            old = target
            new = var_name.get().strip()
            if not new:
                return
            if any(c in new for c in '\\/:*?"<>|'):
                messagebox.showwarning("名字不合法", "名字里不能包含 \\/:*?\"<>|", parent=dlg)
                return
            src = os.path.join(self.download_dir, old)
            dst = os.path.join(self.download_dir, new + os.path.splitext(old)[1])
            if os.path.abspath(src) == os.path.abspath(dst):
                dlg.destroy()
                return
            if os.path.exists(dst):
                if not messagebox.askyesno("已存在", f"「{os.path.basename(dst)}」已存在，覆盖吗？", parent=dlg):
                    return
                try:
                    os.remove(dst)
                except OSError as e:
                    messagebox.showerror("失败", f"无法覆盖：{e}", parent=dlg)
                    return
            try:
                os.rename(src, dst)
            except OSError as e:
                messagebox.showerror("失败", f"重命名失败：{e}", parent=dlg)
                return
            self._log(f"✓ 已重命名：{old} → {os.path.basename(dst)}")
            dlg.destroy()

        btnf = ttk.Frame(dlg, padding=10)
        btnf.pack(fill="x")
        ttk.Button(btnf, text="确定", command=do_rename).pack(side="right")
        ttk.Button(btnf, text="取消", command=dlg.destroy).pack(side="right", padx=(0, 6))
        dlg.bind("<Return>", lambda e: do_rename())
        dlg.bind("<Escape>", lambda e: dlg.destroy())

    def _has_auth(self):
        auth_file = os.path.expanduser(r"~\.config\wx-channels\auth.json")
        if not os.path.isfile(auth_file):
            try:
                out = subprocess.run([self.exe, "status"], capture_output=True,
                                     text=True, encoding="utf-8", errors="replace",
                                     creationflags=subprocess.CREATE_NO_WINDOW, timeout=30).stdout
                return "已保存" in (out or "")
            except Exception:
                return False
        return True

    def on_login(self):
        if self.logging_in or self.running:
            return
        if self._has_auth():
            if not messagebox.askyesno(
                "已有登录记录",
                "当前已保存登录记录，平时下载不需要重新扫码。\n\n"
                "只有下载一直报错、且重试无效时才需要重新登录。\n"
                "确定要覆盖并重新扫码吗？"):
                self._log("已取消重新登录。")
                return
        self.logging_in = True
        self.btn_login.configure(state="disabled")
        self._log("正在弹出浏览器登录页（腾讯元宝）… 请用手机微信扫码，登录成功后窗口自动关闭。")
        threading.Thread(target=self._run_login, daemon=True).start()

    def _run_login(self):
        try:
            p = subprocess.run([self.exe, "login"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               creationflags=subprocess.CREATE_NO_WINDOW, timeout=600)
            ok = p.returncode == 0
            self._log("✓ 登录成功" if ok else "✗ 登录未完成（窗口被关闭或扫码超时，可再点一次重试）")
        except Exception as e:
            self._log(f"✗ 登录出错：{e}")
        finally:
            self.after(0, lambda: self.btn_login.configure(state="normal"))
            self.logging_in = False

    def on_download(self):
        if self.running:
            return
        raw = self.txt.get("1.0", "end").strip()
        if not raw:
            messagebox.showinfo("提示", "先粘贴分享链接")
            return
        links = URL_RE.findall(raw)
        if not links:
            messagebox.showwarning("没有链接", "没找到链接。请粘贴微信「分享 → 复制链接」得到的 https://weixin.qq.com/sph/... 链接")
            return
        todo = [u for u in links if link_key(u) not in self._downloaded]
        skipped = len(links) - len(todo)
        if skipped:
            self._log(f"跳过 {skipped} 条已下载过的链接。")
        if not todo:
            messagebox.showinfo("已下载", "这些链接之前都下载过了，不重复下载。")
            return
        self.running = True
        self.btn_dl.configure(state="disabled", text="下载中…")
        threading.Thread(target=self._run, args=(todo,), daemon=True).start()

    @staticmethod
    def _digits_from_name(fn):
        """从文件名的描述部分取第一串数字。

        只看文件名本身（绝不含路径），且末尾下载器附加的 12 位哈希（-xxxxxxxxxxxx）
        不算数字来源——哈希里的数字是无意义的。
        """
        stem = os.path.splitext(os.path.basename(fn))[0]
        m = re.search(r"-[0-9a-fA-F]{12}$", stem)
        if m:
            stem = stem[: m.start()]
        m = re.search(r"\d+", stem)
        return m.group(0) if m else None

    def _rename_to_number(self, path):
        """视频名里有数字就用数字命名（如 型号2013xxx → 2013.mp4）；没有数字保持原名。"""
        fn = os.path.basename(path)
        digits = self._digits_from_name(fn)
        if not digits:
            return path
        ext = os.path.splitext(fn)[1]
        target = os.path.join(os.path.dirname(path), digits + ext)
        if os.path.abspath(target) == os.path.abspath(path):
            return path
        n = 2
        while os.path.exists(target):
            target = os.path.join(os.path.dirname(path), f"{digits}-{n}{ext}")
            n += 1
        try:
            os.rename(path, target)
            return target
        except OSError:
            return path

    def _run(self, links):
        try:
            self._log(f"开始下载 {len(links)} 个视频…")
            os.makedirs(self.download_dir, exist_ok=True)
            for i, link in enumerate(links, 1):
                self.after(0, self._set_progress, f"({i}/{len(links)}) {link}")
                self._log(f"[{i}/{len(links)}] {link}")
                before = set(os.listdir(self.download_dir))
                p = subprocess.run(
                    [self.exe, "download", "--output", self.download_dir, link],
                    capture_output=True, text=True,
                    encoding="utf-8", errors="replace",
                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=600,
                )
                out = (p.stdout or "") + (p.stderr or "")
                saved = [ln.strip() for ln in out.splitlines()
                         if ln.strip().startswith(("已保存：", "已下载", "完成："))]
                for ln in saved:
                    self._log(ln)
                if p.returncode != 0:
                    tail = [ln.strip() for ln in out.splitlines() if ln.strip()][-3:]
                    self._log("✗ 失败：" + (" | ".join(tail) if tail else "未知错误"))
                else:
                    self._save_records(link)   # 记住这条，重开工具也不再下
                    # 自动重命名：只处理视频文件；.wx-*.json 是下载器记录文件，不动
                    after = set(os.listdir(self.download_dir)) - before
                    videos = sorted(f for f in after
                                    if f.lower().endswith(VIDEO_EXTS)
                                    and os.path.isfile(os.path.join(self.download_dir, f)))
                    renamed = False
                    for fn in videos:
                        full = os.path.join(self.download_dir, fn)
                        new_full = self._rename_to_number(full)
                        new_fn = os.path.basename(new_full)
                        self.last_file = new_fn
                        if new_fn != fn:
                            renamed = True
                            self._log(f"✓ 已重命名：{fn} → {new_fn}")
                        else:
                            self._log(f"✓ 已下载：{new_fn}")
                    if renamed:
                        # 视频被改名后，对应的下载记录已失效，清掉避免残留
                        for fn in after:
                            if RECEIPT_RE.match(fn):
                                try:
                                    os.remove(os.path.join(self.download_dir, fn))
                                except OSError:
                                    pass
            self._log("全部任务结束。")
        except Exception as e:
            self._log(f"✗ 出错：{e}")
        finally:
            self.after(0, self._done)

    def _set_progress(self, text):
        self.progress.configure(text=text)

    def _done(self):
        self.running = False
        self.btn_dl.configure(state="normal", text="下载")


if __name__ == "__main__":
    App().mainloop()
