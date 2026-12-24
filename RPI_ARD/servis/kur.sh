#!/bin/bash
# Pi açılınca araç programı ve kamera yayını kendiliğinden başlasın diye
# systemd servislerini kurar. Pi'de, reponun içinden çalıştır:
#     sudo bash RPI_ARD/servis/kur.sh
# Açılışta ARM her zaman kapalıdır; servis motorları kendiliğinden döndürmez.
set -euo pipefail

if [ "$(id -u)" -ne 0 ] || [ -z "${SUDO_USER:-}" ]; then
    echo "sudo ile çalıştır: sudo bash $0" >&2
    exit 1
fi
SERVIS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KOD="$(dirname "$SERVIS")/Rpi_to_ard"
MTX=/usr/local/bin/mediamtx

if [ ! -x "$MTX" ]; then
    echo "Önce MediaMTX'i kur: https://github.com/bluenviron/mediamtx/releases" >&2
    echo "linux_arm64 paketindeki 'mediamtx' dosyasını $MTX olarak kopyala." >&2
    exit 1
fi

apt-get install -y ffmpeg v4l-utils python3-serial
usermod -aG dialout,video "$SUDO_USER"      # seri port ve kamera izni

servis_yaz() {   # ad, açıklama, sonra başlasın, komut
    cat > "/etc/systemd/system/$1.service" <<BIRIM
[Unit]
Description=$2
After=$3
StartLimitIntervalSec=0

[Service]
User=$SUDO_USER
WorkingDirectory=$KOD
Environment=PYTHONUNBUFFERED=1
ExecStart=$4
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
BIRIM
}

servis_yaz basilix-mediamtx "BASILIX RTSP sunucusu" network.target "$MTX \"$SERVIS/mediamtx.yml\""
servis_yaz basilix-kamera "BASILIX kamera yayini" basilix-mediamtx.service "/usr/bin/python3 \"$KOD/cam_conn.py\""
servis_yaz basilix-arac "BASILIX arac programi" network.target "/usr/bin/python3 \"$KOD/ag_arac.py\""

systemctl daemon-reload
systemctl enable basilix-mediamtx basilix-kamera basilix-arac
systemctl restart basilix-mediamtx basilix-kamera basilix-arac
echo "Tamam. Durum:   systemctl status 'basilix-*'"
echo "Kayıtlar:       journalctl -u basilix-arac -f"
echo "Elle denemeden önce durdur: sudo systemctl stop basilix-arac"
