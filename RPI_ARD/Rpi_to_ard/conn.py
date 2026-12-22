import cv2

url = "rtsp://kullanici:sifre@192.168.1.100:554/stream1"
cap = cv2.VideoCapture(url)

if not cap.isOpened():
    raise RuntimeError("RTSP akışı açılamadı.")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    cv2.imshow("RTSP", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()