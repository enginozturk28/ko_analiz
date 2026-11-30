# -*- coding: utf-8 -*-
"""Kilitlenme sınaması: kendi sürecimizde, kilit bekleyen bir iş parçacığına ait pencere varken pencere listesi alınır.
Eski yöntem (GetWindowText) o pencereye mesaj gönderip yanıt beklediği için TAKILIR; yeni yöntem takılmaz."""
import os, sys, time, threading, ctypes
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk
import capture

lock = threading.RLock()
ready, blocked = threading.Event(), threading.Event()
hw = {}


def tk_thread():                         # mini pencere gibi: kendi penceresi var, veri için motorun kilidini bekliyor
    root = tk.Tk()
    root.title("kilit-sinama-penceresi")
    root.geometry("120x40+10+10")
    root.update()
    hw["id"] = root.winfo_id()

    def tick():
        ready.set()
        blocked.set()
        with lock:                       # motor kilidi tutuyor: burada bekler ve Windows mesajlarını işleyemez
            pass
        root.after(200, root.destroy)
    root.after(50, tick)
    root.mainloop()


lock.acquire()                           # "motor" kilidi aldı (uyarı işliyor)
t = threading.Thread(target=tk_thread, daemon=True)
t.start()
blocked.wait(5)
time.sleep(0.3)

res = {}
def new():
    res["new"] = [w["title"] for w in capture.list_windows()]
def old():                               # 4.15'teki yöntem
    u = ctypes.windll.user32
    top = u.GetAncestor(hw["id"], 2)     # GA_ROOT
    n = u.GetWindowTextLengthW(top)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(top, buf, n + 1)
    res["old"] = buf.value

a = threading.Thread(target=new, daemon=True); a.start(); a.join(4)
print("yeni yöntem (InternalGetWindowText): %s" % ("TAMAM, %d pencere, sınama penceresi listede: %s" % (len(res["new"]), "kilit-sinama-penceresi" in res["new"]) if "new" in res else "TAKILDI"))
b = threading.Thread(target=old, daemon=True); b.start(); b.join(3)
print("eski yöntem (GetWindowText): %s" % ("yanıt verdi: " + repr(res["old"]) if "old" in res else "TAKILDI (kilit bırakılana kadar yanıt yok)"))
lock.release()
b.join(3)
print("kilit bırakıldıktan sonra eski yöntem: %s" % ("yanıt verdi" if "old" in res else "hâlâ takılı"))
assert "new" in res and "kilit-sinama-penceresi" in res["new"]
print("kilitlenme sınaması: TAMAM")
