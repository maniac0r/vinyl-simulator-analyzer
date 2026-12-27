"""GUI test: Tools → “Recording module and live analysis…” with a simulated ADC - recognising and the green highlight of the last ADC, repeated scanning
(hot-plug), the memory of settings, gain, Record/Pause/STOP, live analysis (a table with highlighting, the TAE curve, the stylus position), noise, editing the recording
(the beginning, save the selected part, cut out, undo, FLAC), disconnecting the ADC during recording.
Requires tkinter and a display (Linux: xvfb-run -a python tests/gui_rec_flow.py). Takes ≈ 60 s."""
import os
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["VSA_CONFIG_DIR"] = tempfile.mkdtemp(prefix="vsa_cfg_")
os.environ["VSA_FAKE_ADC"] = "1"
os.environ.setdefault("VSA_THEME", "light")
from tkinter import messagebox          # noqa: E402

FAIL = []
infos = []


def check(name, cond, detail=""):
    print("  ", "OK  " if cond else "FAIL", name, detail, flush=True)
    if not cond:
        FAIL.append(name)


messagebox.showinfo = lambda *a, **k: infos.append(("info",) + a)
messagebox.showerror = lambda *a, **k: infos.append(("err",) + a)
messagebox.showwarning = lambda *a, **k: infos.append(("warn",) + a)
messagebox.askyesno = lambda *a, **k: True
from tkinter import filedialog          # noqa: E402
import vsa.gui as G                      # noqa: E402
from vsa.rec import config, spool        # noqa: E402

OUT = tempfile.mkdtemp(prefix="vsa_rec_gui_")
DEV1 = "Simulated ADC (Test LP)"
KEY1 = DEV1 + "|Simulated"
cfg = config.load()
cfg.update(lp="ap", track=9, fs=48000, fmt="24", device=KEY1, out_dir=OUT, rescan_s=0.5)
config.save(cfg)
app = G.App()
app.auto_open.set(False)
app.setup.arm_eff_length_mm = 237.0
analyzed = []
app.analyze_recording = lambda path, lp, no: analyzed.append((path, lp, no))


def pump(cond, timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.update()
        if cond():
            return True
        time.sleep(0.02)
    app.update()
    return cond()


def run():
    app.open_recorder()
    w = app._rec_win
    be = w.backend
    be.speed = 8.0
    check("the window opened with the simulated ADC", w is not None and be.kind == "fake")
    check("ADCs found, the last ADC is selected", pump(lambda: w._sel_dev() is not None and KEY1 in w.caps), str([d.key for d in w.devices]))
    green = "#2fbf5b"
    check("the last ADC is ready: a green frame and text", w.dev_frame.cget("background") == green and "ready" in w.lbl_ready.cget("text"), w.lbl_ready.cget("text"))
    check("the ready ADC is marked ● in the list", w.cb_dev["values"][0].startswith("● "), str(w.cb_dev["values"]))
    try:
        w.cb_dev.tk.eval("ttk::combobox::Post %s" % w.cb_dev)
        pump(lambda: False, 0.4)
        pd = w.cb_dev.tk.eval("ttk::combobox::PopdownWindow %s" % w.cb_dev)
        bg = w.cb_dev.tk.call("%s.f.l" % pd, "itemcget", 0, "-background")
        bg1 = w.cb_dev.tk.call("%s.f.l" % pd, "itemcget", 1, "-background")
        check("a green background of the ready ADC in the drop-down list (the other one not)", str(bg) == "#d6f5df" and str(bg1) != "#d6f5df", "%s / %s" % (bg, bg1))
        w.cb_dev.tk.eval("ttk::combobox::Unpost %s" % w.cb_dev)
    except Exception as e:
        check("a green background of the ready ADC in the drop-down list (the other one not)", False, str(e))
    check("sampling rates and bit depths according to the ADC", w.cb_fs["values"] == ("44100 Hz", "48000 Hz", "96000 Hz", "192000 Hz") and w.fs_var.get() == "48000 Hz"
          and w.fmt_var.get() == "24 bit" and "32 bit (float)" in w.cb_fmt["values"], "%s | %s" % (w.cb_fs["values"], w.cb_fmt["values"]))
    n0 = be.refresh_count
    pump(lambda: False, 2.2)
    check("scanning of the ADCs every ~0.5 s (set) - at least 3× in 2 s", be.refresh_count - n0 >= 3, str(be.refresh_count - n0))
    # hot-plug
    be.set_plugged(DEV1, False)
    check("a disconnected ADC: a red frame and text", pump(lambda: "not connected" in w.lbl_ready.cget("text"), 5) and w.dev_frame.cget("background") != green, w.lbl_ready.cget("text"))
    check("Record is disabled without an ADC", str(w.btn_rec.cget("state")) == "disabled")
    be.set_plugged(DEV1, True)
    check("the ADC connected: green again (within a few seconds)", pump(lambda: w.dev_frame.cget("background") == green and "ready" in w.lbl_ready.cget("text"), 5))
    check("Record is enabled", pump(lambda: str(w.btn_rec.cget("state")) == "normal", 3))
    # the Record button is a custom label (a tk.Button would not be red on macOS): a click calls the command only in the normal state
    from vsa.rec.widgets import BigButton
    hits = []
    bb = BigButton(w, "x", lambda: hits.append(1), width=5)
    bb.place(x=0, y=0)
    w.update()
    def click(b):
        b.event_generate("<ButtonPress-1>", x=3, y=3)
        b.event_generate("<ButtonRelease-1>", x=3, y=3)
        w.update()
    click(bb)
    bb.configure(state="disabled")
    click(bb)
    ok_dis = (str(bb.cget("state")) == "disabled" and len(hits) == 1)
    bb.configure(state="normal", text="y")
    click(bb)
    check("BigButton: a click calls the command, not in the disabled state, cget/configure work", ok_dis and len(hits) == 2 and bb.cget("text") == "y", hits)
    bb.destroy()
    # the choice of another ADC is remembered
    w.cb_dev.current(1)
    w._dev_chosen()
    check("the selected other ADC is saved as the last one", config.load()["device"].startswith("Simulated ADC - 48 kHz only"), config.load()["device"])
    check("the new ADC has other parameters (48 kHz only) and 4 channels = 2 pairs", pump(lambda: tuple(w.cb_fs["values"]) == ("48000 Hz",) and len(w.cb_pair["values"]) == 2), str(w.cb_fs["values"]) + str(w.cb_pair["values"]))
    w.cb_dev.current(0)
    w._dev_chosen()
    pump(lambda: tuple(w.cb_fs["values"]) == ("44100 Hz", "48000 Hz", "96000 Hz", "192000 Hz"))
    # gain
    w.sl["master"][0].set(6.0)
    w._gain_changed("master")
    w.sl["l"][0].set(-3.0)
    w._gain_changed("l")
    check("gain sliders → engine", abs(w.engine.gains_db["master"] - 6.0) < 1e-9 and abs(w.engine.gains_db["l"] + 3.0) < 1e-9)
    w._gain_reset("master")
    w._gain_reset("l")
    # level preview
    w._toggle_monitor()
    check("level preview: the state monitor and the meter is alive", w.engine.state == "monitor" and pump(lambda: w.engine.snapshot().get("meter") is not None and w.engine.snapshot()["monitor_s"] > 1.0))
    n0 = be.refresh_count
    pump(lambda: False, 1.5)
    check("during the preview the ADCs are not searched again", be.refresh_count == n0, "%d → %d" % (n0, be.refresh_count))
    w._toggle_monitor()
    check("stopping the preview → idle, the ADCs are scanned again", w.engine.state == "idle" and pump(lambda: be.refresh_count > n0, 3))
    # recording with live analysis of Track 9 (from silence with the stylus in the air)
    w.cb_track.current([i for i, t in enumerate(w._tracks) if t is not None and t.no == 9][0])
    w._track_changed()
    w._record()
    check("Record → recording with live analysis", w.engine.state == "recording" and w.live is not None)
    n0 = be.refresh_count
    check("the live analysis has a result", pump(lambda: w.tree.get_children() != (), 40), w.lbl_live.cget("text"))
    items = [w.tree.item(i) for i in w.tree.get_children()]
    check("the first quantity is IMD ★ and it is highlighted (prio2)", items and "IMD (mean" in items[0]["text"] and "prio2" in items[0]["tags"] and "★" in items[0]["text"], str(items[0]["text"] if items else ""))
    check("the quantities for the purpose of the track are marked ▶", any("prio1" in it["tags"] for it in items) and any("prio1" not in it["tags"] and "prio2" not in it["tags"] for it in items))
    check("during recording the ADCs are not searched", be.refresh_count == n0)
    pump(lambda: w.live.position() and w.live.position().get("r_mm") is not None, 20)
    pos = w.live.position()
    check("the stylus position was calculated and drawn (the TAE curve + the view from above)", pos is not None and pos.get("r_mm") and w.tae is not None and len(w.tae_view.find_all()) > 20 and len(w.top.find_all()) > 10)
    w._mark_now()
    check("“The track started now” overwrites the start", w.engine.session.activity.forced_onset is not None)
    w.engine.session.activity.clear_mark()
    pump(lambda: w.noise.get()["chain"] is not None, 30)
    check("the noise panel: the chain noise is filled in", w.noise.get()["chain"] is not None)
    w._update_noise()
    check("the noise panel shows values", w.noise_panel.vars[("chain", 0)].get() != "-", w.noise_panel.vars[("chain", 0)].get())
    t1 = w.engine.time_now()
    w._pause()
    check("pause: the state paused, the button Resume", w.engine.state == "paused" and "Resume" in w.btn_pause.cget("text"))
    pump(lambda: False, 0.5)
    check("the pause stops the recording time", abs(w.engine.time_now() - t1) < 0.3)
    w._pause()
    check("Resume → recording", w.engine.state == "recording")
    for v in w.show.values():
        pass
    pump(lambda: w.engine.time_now() > 12.0, 30)
    # the views are drawn
    for key in ("w1", "w2"):
        check("the waveform %s is drawn" % key, len(w.wv[key][0].find_all()) > 8)
    check("the spectrogram and the FFT are drawn", pump(lambda: len(w.spec.find_all()) > 5 and len(w.fft.find_all()) > 20, 5))
    w.show["w2"].set(False)
    w._layout_views()
    check("hiding a view", "w2" not in w._shown and len(w._shown) == 3)
    w.show["w2"].set(True)
    w._layout_views()
    # STOP → cut
    w._stop()
    check("STOP → idle and the recording is in the editor", w.engine.state == "idle" and w.editor.reader is not None and w.nb.index(w.nb.select()) == 1)
    path = w.editor.path
    check("the recording file exists in the selected folder", os.path.dirname(path) == OUT and os.path.exists(path) and path.endswith(".wav"), path)
    check("a single “track” in the list of the recording", len(w.editor.tree.get_children()) == 1)
    total0 = w.editor.segs.total
    w.editor.select_intro()
    check("marking the beginning (before the start of the signal)", w.editor.sel_frames is not None and w.editor.sel_frames[0] == 0 and 5 * 48000 < w.editor.sel_frames[1] < 9 * 48000, str(w.editor.sel_frames))
    sel_out = os.path.join(OUT, "selection.wav")
    orig_save = filedialog.asksaveasfilename
    filedialog.asksaveasfilename = lambda **k: sel_out
    w.editor.save_selection()
    r = spool.open_reader(sel_out)
    check("save the selection: the file has the length of the selection", r.frames == w.editor.sel_frames[1] - w.editor.sel_frames[0], str(r.frames))
    w.editor.cut()
    check("cut out the selection: a shorter recording, the seam is not drawn at the edge", w.editor.segs.total == total0 - (w.editor.sel_frames[1] if w.editor.sel_frames else 0) or w.editor.segs.total < total0)
    check("after the cut the edit is recorded in the list", "cut sections" in w.editor.tree.item(w.editor.tree.get_children()[0])["values"][4])
    w.editor.sel_frames = (1000, 3000)
    w.editor.cut()
    check("second cut", len(w.editor.segs.ranges) == 2 and len(w.editor.segs.seam_positions()) == 1)
    w.editor.undo()
    w.editor.undo()
    check("Undo (2×) returns the original length", w.editor.segs.total == total0)
    w.editor.sel_frames = (48000, 96000)
    w.editor.cut()
    out_flac = os.path.join(OUT, "edited.flac")
    filedialog.asksaveasfilename = lambda **k: out_flac
    w.editor.cont_var.set("FLAC")
    w.editor.save_all()
    rf = spool.open_reader(out_flac)
    check("save the edited recording as FLAC", rf.kind == "flac" and rf.frames == total0 - 48000, "%d vs %d" % (rf.frames, total0 - 48000))
    w.editor.zoom(0.5)
    w.editor.zoom_all()
    w.editor._wheel(1, 3.0)
    check("zoom works", w.editor._view[1] - w.editor._view[0] < w.editor.total_s())
    w.editor._analyze()
    check("Analyse → the main window gets the file and track 9", len(analyzed) == 1 and analyzed[0][1:] == ("ap", 9) and analyzed[0][0].endswith("_edited.wav") and os.path.exists(analyzed[0][0]), str(analyzed))
    filedialog.asksaveasfilename = orig_save
    # recording without live analysis, FLAC, 16 bit
    w.cb_track.current(0)
    w._track_changed()
    w.cont_var.set("FLAC")
    w.fmt_var.set("16 bit")
    w._param_changed()
    w._record()
    check("recording without live analysis (only a file)", w.engine.state == "recording" and w.live is None)
    pump(lambda: w.engine.time_now() > 3.0, 20)
    w._stop()
    check("FLAC 16 bit from the window", w.editor.path.endswith(".flac") and w.editor.reader.bits == 16, w.editor.path)
    # disconnecting the ADC during recording
    w.cont_var.set("WAV")
    w._record()
    pump(lambda: w.engine.time_now() > 2.0, 20)
    be.streams[-1].fail_at = 0.0
    check("disconnecting during recording: a warning and the recording in the editor", pump(lambda: any(i[0] == "warn" for i in infos) and w.engine.state == "idle", 10), str(infos[-1:]))
    check("the interrupted recording opened in the editor", w.editor.reader is not None and w.editor.reader.frames > 2 * 48000)
    # memory of settings after closing
    c = config.load()
    check("the settings are saved (ADC, sampling, format)", c["device"] == KEY1 and c["fs"] == 48000 and c["fmt"] == "16" and c["out_dir"] == OUT, str({k: c[k] for k in ("device", "fs", "fmt", "out_dir")}))
    w.close()
    check("the window closed", app._rec_win is None)
    app.open_recorder()
    w2 = app._rec_win
    w2.backend.speed = 8.0
    pump(lambda: w2._sel_dev() is not None and KEY1 in w2.caps)
    check("after reopening: the last ADC and the parameters were restored", w2.fmt_var.get() == "16 bit" and w2.fs_var.get() == "48000 Hz" and "ready" in w2.lbl_ready.cget("text"))
    w2.close()


try:
    run()
except Exception:
    import traceback
    traceback.print_exc()
    FAIL.append("exception")
try:
    app.destroy()
except Exception:
    pass
print("\n%s" % ("ALL OK" if not FAIL else "FAILURES: " + ", ".join(FAIL)))
sys.exit(1 if FAIL else 0)
