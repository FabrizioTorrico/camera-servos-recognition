# Sistema de Reconocimiento y Seguimiento con Cámara y Servos

Este proyecto implementa un sistema de vigilancia y seguimiento automático de personas utilizando visión artificial (YOLO), una cámara remota y un soporte robótico de dos ejes (Pan/Tilt) controlado por un ESP32.

## 📂 Estructura del Proyecto

El sistema se divide en tres módulos principales:

1.  **CentralServer**: El "cerebro" del sistema.

    - Ejecuta el modelo de IA (YOLO) para detectar personas.
    - Procesa la lógica de control (calcular cuánto mover los servos).
    - Provee una interfaz Web para visualizar el video y controlar manualmente.
    - Se comunica con la cámara y el ESP32 vía WiFi (Sockets).

2.  **Esp32Motors**: El controlador de hardware.

    - Código C++ (PlatformIO) para el microcontrolador ESP32.
    - Controla dos servomotores (Pan y Tilt) para mover la cámara.
    - Recibe comandos del servidor central.

3.  **RaspberryPiCamera**: El "ojo" del sistema.
    - Script en Python para capturar video de una cámara USB o módulo de cámara.
    - Envía el stream de video comprimido al servidor central vía WiFi.

## 🚀 Instalación y Configuración

Sigue estos pasos para poner en marcha cada componente. **Importante:** Debes configurar las IPs y credenciales en cada módulo antes de iniciar.

### 1. Configuración de Datos Sensibles

Por seguridad, los archivos de configuración no se incluyen en el repositorio. Debes crearlos basándote en los ejemplos proveídos.

- **En `CentralServer/`**:

  - Copia `config_example.py` a `config.py`.
  - Edita `config.py`: Ajusta puertos si es necesario (generalmente los defaults funcionan).

- **En `RaspberryPiCamera/`**:

  - Copia `config_example.py` a `config.py`.
  - Edita `config.py`: Coloca la **IP de la computadora que corre el CentralServer** en `SERVER_IP`.

- **En `Esp32Motors/include/`**:
  - Copia `secrets_example.h` a `secrets.h`.
  - Edita `secrets.h`:
    - `WIFI_SSID` / `WIFI_PASSWORD`: Credenciales de tu red WiFi.
    - `SERVER_IP`: La IP de la computadora que corre el CentralServer.

---

### 2. CentralServer (PC Principal)

Este componente debe correr en una máquina potente (preferiblemente con GPU, aunque YOLO 'n' models corren bien en CPU).

**Requisitos:**

- [Pixi](https://pixi.sh/) (Gestor de paquetes) o Python instalado manualmente.
- Modelos YOLO (`yolov8n.pt` o `yolo11s.pt`) deben estar en la carpeta (se descargarán automáticamente al correr si usas `ultralytics`).

**Pasos:**

1.  Navega a la carpeta: `cd CentralServer`
2.  Instala dependencias y corre el servidor (si usas Pixi):
    ```bash
    pixi install
    pixi run python server.py
    ```
3.  Verás logs indicando que espera conexiones de Video (Puerto 8081) y ESP32 (Puerto 5555).
4.  Accede a la web en: `http://localhost:8000`

### 3. Esp32Motors (Hardware)

**Hardware:**

- ESP32 (DevKit V1 o similar).
- 2 Servomotores (SG90 o MG996R).
  - Servo Horizontal (Pan) -> GPIO 26
  - Servo Vertical (Tilt) -> GPIO 27

**Pasos:**

1.  Abre la carpeta `Esp32Motors` en VSCode con la extensión **PlatformIO**.
2.  Asegúrate de haber creado el archivo `include/secrets.h` como se indicó arriba.
3.  Conecta el ESP32 por USB.
4.  Dale al botón de **Upload** (flecha) en PlatformIO o escribe en la terminal con platormio instalado:
    ```bash
    pio run -t upload
    pio device monitor
    ```
5.  Abre el Monitor Serial para verificar que se conecte al WiFi y al Servidor Central.

### 4. RaspberryPiCamera (Cámara Remota)

Puede correr en una Raspberry Pi, otra Laptop, o incluso la misma PC (si cambias la IP a localhost).

**Pasos:**

1.  Navega a la carpeta: `cd RaspberryPiCamera`
2.  Instala dependencias:
    ```bash
    pip install -r requirements.txt
    ```
3.  Asegúrate de haber creado `config.py` con la IP correcta del servidor.
4.  Ejecuta el script:
    ```bash
    python camera.py
    ```

---

## 🎮 Integración y Uso

1.  **Orden de Encendido:**

    1.  Inicia el **CentralServer**.
    2.  Conecta el **ESP32**. Verás en los logs del servidor: `✅ ESP32 Conectado`.
    3.  Inicia el script **Camera**. Verás en los logs del servidor: `✅ Cámara conectada` y luego la imagen en la web.

2.  **Modos de Operación:**
    - **AUTO**: El sistema detecta personas. Si la persona se aleja del centro, el servidor envía comandos al ESP32 para mover la cámara y centrarla.
      - _Indicador:_ Texto amarillo en video "MODO: AUTO".
    - **MANUAL**: Controlas la cámara con el teclado desde la web.
      - Teclas: `W`, `A`, `S`, `D`.
      - Cambio de modo: Tecla `M` o botón en pantalla.
      - _Indicador:_ Texto rojo en video "MODO: MANUAL".

## ⚠️ Notas Finales

- Recuerda que los archivos `config.py` y `secrets.h` están en el `.gitignore` para no subir tus claves o direcciones IP privadas al repositorio. **Es lo primero que debes generar al clonar.**
