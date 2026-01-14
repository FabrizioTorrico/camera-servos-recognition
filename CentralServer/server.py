import logging
import socket
import struct
import threading
import time
from contextlib import asynccontextmanager
from typing import Optional

import cv2
import numpy as np
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse
from ultralytics import YOLO

# --- CONFIGURACIÓN DE LOGGING ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("RobotSystem")


# --- CONFIGURACIÓN CONSTANTE ---
try:
    from config import Config
except ImportError:
    # Fallback config if config.py is missing (e.g. first run)
    # This ensures the code acts robustly, but ideally config.py should exist.
    class Config:
        HOST_IP = "0.0.0.0"
        PORT_ESP32 = 5555
        PORT_VIDEO = 8081
        WEB_PORT = 8000
        SENSITIVITY = 3
        TIMEOUT_AUTO = 10
        SERVO_MIN = 0
        SERVO_MAX = 180
        YOLO_MODEL = "yolo11s.pt"


# --- GESTIÓN DE ESTADO (Thread-Safe ish) ---
class RobotState:
    def __init__(self):
        self.pan = 90
        self.tilt = 70
        self.mode = "AUTO"
        self.last_seen = time.time()
        self.current_frame: Optional[bytes] = None
        self.running = True
        self._lock = threading.Lock()

    def update_position(self, delta_pan=0, delta_tilt=0):
        with self._lock:
            self.pan = max(
                Config.SERVO_MIN, min(Config.SERVO_MAX, self.pan + delta_pan)
            )
            self.tilt = max(
                Config.SERVO_MIN, min(Config.SERVO_MAX, self.tilt + delta_tilt)
            )

    def set_mode(self, mode: str):
        with self._lock:
            self.mode = mode
            if mode == "AUTO":
                self.reset_center()

    def reset_center(self):
        self.pan = 90
        self.tilt = 70


# Instancia global del estado
state = RobotState()


# --- MÓDULO ESP32 (COMUNICACIÓN) ---
class ESP32Server(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.client_conn: Optional[socket.socket] = None
        self.last_pan_sent = -1
        self.last_tilt_sent = -1

    def run(self):
        try:
            self.sock.bind((Config.HOST_IP, Config.PORT_ESP32))
            self.sock.listen(1)
            logger.info(f"🤖 Servidor ESP32 esperando en puerto {Config.PORT_ESP32}...")

            while state.running:
                self.sock.settimeout(1.0)
                try:
                    client, addr = self.sock.accept()
                    logger.info(f"✅ ESP32 Conectado: {addr}")
                    self.client_conn = client
                    self.client_conn.settimeout(None)

                    # Bucle para mantener la conexión viva y detectar desconexión
                    while state.running:
                        try:
                            data = client.recv(1024)
                            if not data:
                                break
                        except Exception:
                            break

                    logger.warning("❌ ESP32 Desconectado")
                    self.close_client()
                except socket.timeout:
                    continue
                except Exception as e:
                    logger.error(f"Error en loop ESP32: {e}")
                    time.sleep(1)
        except Exception as e:
            logger.critical(f"Fallo fatal en servidor ESP32: {e}")

    def send_movement(self, force=False):
        """Envía comandos solo si hubo cambios significativos."""
        if not self.client_conn:
            return

        try:
            # Leemos el estado actual (copia local para atomicidad)
            p, t = state.pan, state.tilt

            # Lógica Anti-Spam
            if force or (
                abs(p - self.last_pan_sent) >= 1 or abs(t - self.last_tilt_sent) >= 1
            ):
                cmd = f"MOV:{int(p)}:{int(t)}\n"
                self.client_conn.sendall(cmd.encode())

                self.last_pan_sent = p
                self.last_tilt_sent = t
                # logger.debug(f"Enviado: {cmd.strip()}")
        except Exception as e:
            logger.error(f"Error enviando comando a ESP32: {e}")
            self.close_client()

    def close_client(self):
        if self.client_conn:
            try:
                self.client_conn.close()
            except:
                pass
            self.client_conn = None
            # Resetear para asegurar envío al reconectar
            self.last_pan_sent = -1
            self.last_tilt_sent = -1


# --- MÓDULO DE VISIÓN (YOLO + CÁMARA) ---
class VideoProcessor(threading.Thread):
    def __init__(self, esp32_server: ESP32Server):
        super().__init__(daemon=True)
        self.esp32 = esp32_server
        self.model = YOLO(Config.YOLO_MODEL)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        logger.info("🚀 Modelo YOLO cargado")

    def recv_all(self, sock, count):
        """Helper para asegurar recepción completa de bytes."""
        buf = b""
        while count:
            newbuf = sock.recv(count)
            if not newbuf:
                return None
            buf += newbuf
            count -= len(newbuf)
        return buf

    def run(self):
        try:
            self.sock.bind((Config.HOST_IP, Config.PORT_VIDEO))
            self.sock.listen(1)
            logger.info(f"📷 Servidor Video esperando en puerto {Config.PORT_VIDEO}...")

            payload_size = struct.calcsize("L")

            while state.running:
                self.sock.settimeout(1.0)
                try:
                    conn, addr = self.sock.accept()
                    logger.info(f"✅ Cámara conectada: {addr}")

                    while state.running:
                        # 1. Recibir tamaño del frame
                        packed_msg_size = self.recv_all(conn, payload_size)
                        if not packed_msg_size:
                            break
                        msg_size = struct.unpack("L", packed_msg_size)[0]

                        # 2. Recibir frame
                        frame_data = self.recv_all(conn, msg_size)
                        if not frame_data:
                            break

                        # 3. Procesar
                        frame = cv2.imdecode(
                            np.frombuffer(frame_data, dtype=np.uint8), cv2.IMREAD_COLOR
                        )
                        if frame is not None:
                            self.process_frame(frame)

                except socket.timeout:
                    continue
                except Exception as e:
                    logger.error(f"Error en conexión de video: {e}")
                    time.sleep(1)
        except Exception as e:
            logger.critical(f"Fallo fatal en servidor Video: {e}")

    def process_frame(self, frame):
        if state.mode == "AUTO":
            self.run_yolo_logic(frame)

        # Siempre actualizamos visuales y enviamos frame a la web
        self.draw_overlays(frame)

        # Enviar movimiento al ESP32 (si estamos en auto, YOLO ya actualizó el state)
        # Si estamos en manual, esto refresca la posición si no se envió antes
        if state.mode == "AUTO":
            self.esp32.send_movement()

        ret, buffer = cv2.imencode(".jpg", frame)
        if ret:
            state.current_frame = buffer.tobytes()

    def run_yolo_logic(self, frame):
        # stream=True y conf=0.5 para eficiencia
        results = self.model(frame, verbose=False, stream=True, conf=0.5)
        person_detected = False

        h_frame, w_frame, _ = frame.shape
        center_x_frame = w_frame // 2
        # center_y_frame ya no es crítico si anulamos el tilt, pero lo dejamos por si acaso
        center_y_frame = h_frame // 2

        # --- CONFIGURACIÓN DE SUAVIDAD ---
        # 1. Rango más amplio (Deadband):
        # Si el error es menor a 60 pixeles, no hace nada. (Antes era 30)
        MARGIN_TOLERANCE = 60

        # 2. Umbral para velocidad rápida:
        # Solo acelera si está MUY lejos (más de 150 pixeles)
        MARGIN_FAST = 150

        for r in results:
            boxes = r.boxes
            # Ordenamos por área (la persona más cerca es la más grande)
            sorted_boxes = sorted(
                boxes,
                key=lambda b: (b.xyxy[0][2] - b.xyxy[0][0])
                * (b.xyxy[0][3] - b.xyxy[0][1]),
                reverse=True,
            )

            for box in sorted_boxes:
                if int(box.cls[0]) == 0:  # Detección de Persona
                    person_detected = True
                    state.last_seen = time.time()

                    x1, y1, x2, y2 = map(int, box.xyxy[0])

                    # Visualización
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)

                    # Calculamos el objetivo (Target)
                    box_width = x2 - x1
                    target_x = x1 + (box_width // 2)

                    # Dibujamos línea central de la persona y del frame para referencia visual
                    cv2.line(
                        frame,
                        (int(target_x), y1),
                        (int(target_x), y2),
                        (0, 255, 255),
                        1,
                    )
                    cv2.line(
                        frame,
                        (center_x_frame, 0),
                        (center_x_frame, h_frame),
                        (100, 100, 100),
                        1,
                    )

                    # Calculamos el error Horizontal (Pan)
                    err_x = target_x - center_x_frame

                    # --- LÓGICA HORIZONTAL (PAN) MEJORADA ---
                    step_pan = 0

                    # Usamos valor absoluto para ver la magnitud del error
                    abs_error_x = abs(err_x)

                    if abs_error_x > MARGIN_FAST:
                        # Si está muy lejos, paso medio (no tan rápido como antes)
                        step_pan = 2
                    elif abs_error_x > MARGIN_TOLERANCE:
                        # Si está fuera del rango de tolerancia, paso lento
                        step_pan = 1
                    else:
                        # Si abs_error_x <= MARGIN_TOLERANCE, estamos "bien", no nos movemos.
                        # Esto es lo que evita que se mueva todo el tiempo.
                        step_pan = 0

                    if step_pan > 0:
                        # Invertimos o mantenemos signo según tu motor (ajusta si va al revés)
                        direction = -1 if err_x > 0 else 1
                        state.update_position(delta_pan=step_pan * direction)

                    # --- LÓGICA VERTICAL (TILT) ---
                    # Desactivada completamente como solicitaste.
                    # El robot mantendrá su altura actual.
                    pass

                    return  # Salimos tras procesar a la persona principal

        # Reset si no hay nadie por mucho tiempo
        if not person_detected and (
            time.time() - state.last_seen > Config.TIMEOUT_AUTO
        ):
            state.reset_center()

    def draw_overlays(self, frame):
        color = (0, 255, 255) if state.mode == "AUTO" else (0, 0, 255)
        cv2.putText(
            frame,
            f"MODO: {state.mode}",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            1,
            color,
            2,
        )


# --- INSTANCIAS DE SERVICIOS ---
esp32_service = ESP32Server()
video_service = VideoProcessor(esp32_server=esp32_service)


# --- WEB SERVER (FastAPI) ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Iniciar hilos al arrancar
    esp32_service.start()
    video_service.start()
    yield
    # Limpieza al cerrar
    state.running = False
    logger.info("Apagando sistema...")


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def get():
    # HTML simple embebido
    return HTMLResponse("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Sistema de Vigilancia IA</title>
        <style>
            body { font-family: Arial, sans-serif; text-align: center; background: #222; color: white; }
            img { border: 5px solid #444; border-radius: 8px; max-width: 100%; height: auto; }
            .controls { margin-top: 20px; padding: 20px; background: #333; border-radius: 10px; display: inline-block;}
            .key { display: inline-block; padding: 10px 20px; margin: 5px; background: #555; border-radius: 5px; font-weight: bold; cursor: pointer; user-select: none;}
            .active { background: #00ff00; color: black; }
        </style>
    </head>
    <body>
        <h1>👁️ Visión Artificial</h1>
        <img src="/video_feed" width="640" height="480" />
        <div style="margin-top: 10px;">
            <p>Modo: <span id="mode-display" style="color: yellow; font-weight:bold;">AUTO</span></p>
        </div>
        <div class="controls">
            <div><span class="key" id="key-w" onclick="send('w')">W</span></div>
            <div>
                <span class="key" id="key-a" onclick="send('a')">A</span>
                <span class="key" id="key-s" onclick="send('s')">S</span>
                <span class="key" id="key-d" onclick="send('d')">D</span>
            </div>
            <div style="margin-top:10px;"><span class="key" id="key-m" onclick="send('m')">CAMBIAR MODO (M)</span></div>
        </div>

        <script>
            const ws = new WebSocket(`ws://${window.location.host}/ws`);
            
            function send(key) {
                ws.send(key);
                highlight(key);
            }

            function highlight(key) {
                const el = document.getElementById(`key-${key}`);
                if(el) {
                    el.classList.add('active');
                    setTimeout(() => el.classList.remove('active'), 200);
                }
            }

            ws.onmessage = (event) => {
                const data = JSON.parse(event.data);
                document.getElementById('mode-display').innerText = data.mode;
            };

            document.addEventListener('keydown', (e) => {
                const key = e.key.toLowerCase();
                if (['w','a','s','d','m'].includes(key)) send(key);
            });
        </script>
    </body>
    </html>
    """)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_text()

            # --- LÓGICA DE CONTROL MANUAL ---
            if data == "m":
                new_mode = "MANUAL" if state.mode == "AUTO" else "AUTO"
                state.set_mode(new_mode)
                # Forzamos envío para asegurar que el servo sepa que cambió algo
                esp32_service.send_movement(force=True)

            elif state.mode == "MANUAL":
                moved = False
                if data == "w":
                    state.update_position(delta_tilt=-Config.SENSITIVITY)
                    moved = True
                if data == "s":
                    state.update_position(delta_tilt=Config.SENSITIVITY)
                    moved = True
                if data == "a":
                    state.update_position(delta_pan=-Config.SENSITIVITY)
                    moved = True
                if data == "d":
                    state.update_position(delta_pan=Config.SENSITIVITY)
                    moved = True

                if moved:
                    esp32_service.send_movement()  # Envío inmediato

            await websocket.send_json({"mode": state.mode})
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"Error WS: {e}")


def generate_frames():
    while state.running:
        if state.current_frame:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + state.current_frame + b"\r\n"
            )
            time.sleep(0.033)  # ~30 FPS Cap
        else:
            time.sleep(0.1)


@app.get("/video_feed")
def video_feed():
    return StreamingResponse(
        generate_frames(), media_type="multipart/x-mixed-replace; boundary=frame"
    )


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=Config.WEB_PORT)
