import socket
import struct
import time

import cv2

try:
    from config import PORT_VIDEO, SERVER_IP
except ImportError:
    # Fallback/Default
    SERVER_IP = '127.0.0.1' 
    PORT_VIDEO = 8081

client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client_socket.connect((SERVER_IP, PORT_VIDEO))
connection = client_socket.makefile('wb')

cam = cv2.VideoCapture(0)
cam.set(3, 640) # Bajar resolución para velocidad (640x480)
cam.set(4, 480)

print("🎥 Enviando video...")

while True:
    ret, frame = cam.read()
    if not ret: break
    
    # Comprimir a JPG antes de enviar (Crucial para velocidad WiFi)
    result, frame = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
    data = frame.tobytes()
    size = len(data)

    # Enviar: Tamaño (4 bytes) + Imagen
    client_socket.sendall(struct.pack("L", size) + data)

cam.release()