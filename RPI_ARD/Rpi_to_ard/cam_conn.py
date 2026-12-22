import os
import signal
import subprocess
import time

# ---------- Ayarlar ----------
KAMERA = "/dev/video0"     # kalıcı yol için /dev/v4l/by-id/...-video-index0
COZUNURLUK = "1280x720"
FPS = 30
MOD = "h264"               # "h264": kameranın H.264'ü aynen aktarılır (CPU ~0)
                           # "mjpeg": MJPEG alınıp Pi'de H.264'e çevrilir (CPU yer)
RTSP_ADRES = "rtsp://127.0.0.1:8554/rov"
BITRATE = "2M"             # sadece mjpeg modunda


def h264_destekli_mi():
    try:
        cikti = subprocess.run(
            ["v4l2-ctl", "-d", KAMERA, "--list-formats-ext"],
            capture_output=True, text=True, timeout=5,
        ).stdout
    except Exception:
        return False
    return "H264" in cikti


def ffmpeg_komutu(mod):
    temel = ["ffmpeg", "-hide_banner", "-loglevel", "warning"]
    if mod == "h264":
        return temel + [
            "-f", "v4l2", "-input_format", "h264",
            "-video_size", COZUNURLUK, "-framerate", str(FPS),
            "-use_wallclock_as_timestamps", "1",
            "-i", KAMERA,
            "-c:v", "copy",
            "-f", "rtsp", "-rtsp_transport", "tcp", RTSP_ADRES,
        ]
    return temel + [
        "-f", "v4l2", "-input_format", "mjpeg",
        "-video_size", COZUNURLUK, "-framerate", str(FPS),
        "-i", KAMERA,
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
        "-b:v", BITRATE, "-g", str(FPS), "-pix_fmt", "yuv420p",
        "-f", "rtsp", "-rtsp_transport", "tcp", RTSP_ADRES,
    ]


def main():
    surec = None
    durdur = False

    def kapat(*_):
        nonlocal durdur
        durdur = True
        if surec is not None and surec.poll() is None:
            surec.terminate()

    signal.signal(signal.SIGTERM, kapat)
    signal.signal(signal.SIGINT, kapat)

    while not durdur:
        if not os.path.exists(KAMERA):
            print("Kamera bulunamadı, bekleniyor...")
            time.sleep(2)
            continue

        mod = MOD
        if mod == "h264" and not h264_destekli_mi():
            print("Kamera H.264 vermiyor, MJPEG moduna geçiliyor")
            mod = "mjpeg"

        komut = ffmpeg_komutu(mod)
        print("Yayın başlıyor:", " ".join(komut))
        surec = subprocess.Popen(komut)
        surec.wait()

        if durdur:
            break
        print("ffmpeg durdu, 2 sn sonra yeniden başlatılıyor")
        time.sleep(2)


if __name__ == "__main__":
    main()